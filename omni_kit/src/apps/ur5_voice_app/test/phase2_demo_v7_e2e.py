#!/usr/bin/env python3
"""phase2_demo_v7_e2e.py — 시연 시나리오 v7 walkthrough harness.

phase2_mvp.launch.py(또는 phase2_real.launch.py)가 실행 중인 상태에서 별도
터미널에서 실행한다. audio_stub_publisher의 헬퍼를 import하여 시나리오 1
(3 발화) + 시나리오 2 (2 발화) 총 5 발화를 차례대로 마이크 캡처 + publish +
STT/LLM/TTS 응답 대기 흐름으로 walk through한다.

v6 대비 변화:
  - 시나리오 1을 freedrive 비의존 + 기존 waypoint 가정으로 3-step 단순화
    (5-step → 3-step). freedrive / save_waypoint × 2 발화는 시나리오 0의
    setup 흐름이라 본 SCENARIO에 박지 않음 — 사용자가 walkthrough 시작 전
    별도로 박거나 free conversation 모드에서 추가.
  - 시나리오 2는 명시 모션 confirm 생략 + 자연어 방향 첫 1회 안내 (system_prompt
    v5 CONFIRM SKIP RULES + DIRECTION GUIDANCE 박스).

기본(PTT only): 5 발화 walkthrough 종료 후 자동 종료.

Free conversation 모드(v6 동일 패턴): PHASE2_DEMO_ALWAYS_ON=true 환경변수
활성화. 5 발화 후 무한 PTT loop 진입. 종료 트리거:
  - "종료해 / 끝내 / 그만하자 / 끝낼게" 발화 (transcript subscriber 매칭)
  - Ctrl+C

VAD는 도입하지 않음 — 매 iteration마다 사용자가 Enter→발화→Enter로 PTT
입력 (시나리오 v7 결정 사항: PR 스코프 단순 유지).

사용:
    # 터미널 1
    ros2 launch ur5_voice_app phase2_mvp.launch.py        # mock 회귀
    # 또는
    ros2 launch ur5_voice_app phase2_real.launch.py       # 실 로봇 e2e

    # 터미널 2 — 기본 (5 발화 후 종료)
    python3 omni_kit/src/apps/ur5_voice_app/test/phase2_demo_v7_e2e.py

    # 터미널 2 — free conversation (5 발화 후 자유 발화 추가)
    PHASE2_DEMO_ALWAYS_ON=true \
        python3 omni_kit/src/apps/ur5_voice_app/test/phase2_demo_v7_e2e.py

각 발화마다:
    Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료
    TTS 응답을 들으면 다음 발화로 진입.

phase2_mvp.launch.py의 mock_driver 기본값이 true이므로 motion-bearing tool
(save_program, run_program, move_to_pose 등)이 srv 호출 없이 canned response만
반환한다. 본 harness는 STT 인식, LLM tool 분류, system_prompt v5 신규 룰
(HOME WAYPOINT DEFAULT / CONFIRM SKIP RULES / DIRECTION GUIDANCE) +
v6 룰 보존 (CONFIRM RESPONSES / NEXT-FLOW SUGGESTION / GRIPPER DEFAULT VALUES)
정합, 자연 응답 흐름을 검증하기 위한 것이며 실 모션은 mock 환경에서
발생하지 않는다.

검증 항목 (시나리오 v7 핵심):
    1. STT 인식 정확도 — voice_stack 로그의 transcript 본문
    2. LLM tool 분류 정합 — [MOCK] dispatch 라인의 tool name + args
       발화 1: list_waypoints — 옵션 발화
       발화 2: save_program(name="X", source="A", target="B",
                            home_waypoint="home",            # 룰 HWD
                            grip_width_mm=37.5,              # 룰 GRIPPER DEFAULT
                            release_width_mm=55.0)
                LLM이 "그리퍼 디폴트로 진행할까요?" 자연 제안 후 사용자 응답으로
                인자 결정 (룰 NEXT-FLOW SUGGESTION 결합).
       발화 3: confirm → run_program(repeat_count=5)         # N회 반복 = 위험,
                                                               confirm 유지
       발화 4: move_to_pose(reference_frame="tool", motion_type="LIN",
                            position_mm.z=50)                 # 룰 CSR — confirm 생략
                + 자연어 방향 첫 발화면 base 매핑 1회 안내 (룰 DG)
       발화 5: move_to_pose(reference_frame="base", motion_type="PTP",
                            position_mm.y=-100)               # "movej" → PTP 추론,
                                                                "오른쪽" → -Y
                + 자연어 방향 두 번째 발화 → 안내 생략
    3. AC-2 latency — transcript → LLM 응답까지 e2e 시간. 시나리오 v7은
       confirm 생략으로 발화 4·5 응답 마진 ↑ 기대.
    4. 자연 응답 흐름 — TTS speak 본문이 시연 시나리오 v7 의도에 맞게 생성.

기존 phase2_demo_e2e.py(v6 7 발화)는 v6 베이스라인 회귀 검증용으로 보존된다.
phase2_mvp_e2e.py(v4 11 발화)도 v4 베이스라인으로 그대로.
"""

from __future__ import annotations

import os
import sys
import threading
import time

# audio_stub_publisher 헬퍼 직접 import — stt_node가 colcon 빌드된 상태여야 함.
# voice_stack에서 띄우는 stt_node와 별도로 publisher 인스턴스만 활용한다.
import rclpy
from stt_node.audio_stub_publisher import (
    SAMPLE_RATE_HZ,
    AudioStubPublisher,
    _record_with_parecord,
)
from voice_robot_interfaces.msg import Utterance


SCENARIO: list[str] = [
    # ── 시나리오 1 (3 발화 — 기존 waypoint 가정, freedrive 비의존) ──────
    "저장된 좌표들 보여줘.",
    "A에서 B로 옮기는 프로그램 X 저장해줘. 그리퍼 디폴트로.",
    "X 5번 반복 실행해줘.",
    # ── 시나리오 2 (2 발화 — 명시 모션 confirm 생략) ─────────────────────
    "tool 기준 위로 50mm 이동해줘.",
    "base 기준 오른쪽 100mm로 movej 해줘.",
]


# Free conversation 종료 키워드. transcript에 부분 문자열로 박히면 종료.
TERMINATION_KEYWORDS: tuple[str, ...] = (
    "종료해",
    "끝내",
    "그만하자",
    "끝낼게",
)


class _TerminationListener:
    """/voice/transcript subscribe — TERMINATION_KEYWORDS 매칭 시 stop_event.set.

    rclpy.spin은 호출자(별도 thread)가 담당. 본 클래스는 콜백만 등록.
    """

    def __init__(self, node, keywords: tuple[str, ...]) -> None:
        self._keywords = keywords
        self._stop = threading.Event()
        self._sub = node.create_subscription(
            Utterance, "/voice/transcript", self._cb, 10,
        )

    def _cb(self, msg: Utterance) -> None:
        text = (msg.text or "").strip()
        for kw in self._keywords:
            if kw in text:
                print(f"\n[stub] 종료 키워드 감지: {kw!r} (transcript={text!r})")
                self._stop.set()
                return

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()


def _is_truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _run_ptt_once(pub: AudioStubPublisher, label: str) -> bool:
    """단일 PTT 발화 — Enter→녹음→Enter→publish. 성공 시 True, 빈 녹음/중단
    시 False. KeyboardInterrupt는 호출자에게 다시 raise한다."""
    print(f"\n--- {label} ---")
    print("Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료")
    pcm = _record_with_parecord(source=None, duration_s=None)
    if pcm.size == 0:
        print("[stub] 녹음된 샘플이 없습니다 — 다시 시도하세요.")
        return False
    pub.publish_pcm(pcm)
    duration = pcm.size / SAMPLE_RATE_HZ
    print(f"[stub] {label} 송출 완료 ({duration:.2f}s) — TTS 응답 대기")
    return True


def main() -> int:
    rclpy.init()
    pub = AudioStubPublisher("/audio/utterance")

    always_on = _is_truthy_env("PHASE2_DEMO_ALWAYS_ON")

    print("\n" + "=" * 70)
    print("시연 시나리오 v7 walkthrough — phase2 마이크 e2e")
    print("=" * 70)
    print()
    print("전제: 시나리오 0 setup이 완료되어 'home', 'A', 'B' waypoint가 이미")
    print("저장되어 있어야 합니다. 부재 시 walkthrough 시작 전 별도 발화로")
    print("박거나 free conversation 모드 활용.")
    print()
    print("각 발화마다:")
    print("  Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료")
    print("  TTS 응답을 들은 후 다음 발화로 진입 (대략 5~15초 소요).")
    print("  중단은 Ctrl+C. mock_driver=true이면 confirm은 자동 승인됩니다.")
    if always_on:
        print()
        print("[PHASE2_DEMO_ALWAYS_ON=true] 5 발화 walkthrough 종료 후 free")
        print("conversation 모드 진입. '종료해/끝내/그만하자' 발화 또는 Ctrl+C로")
        print("종료.")
    print()

    started = time.monotonic()
    for idx, expected in enumerate(SCENARIO, start=1):
        print(f'\n기대 발화 {idx}/{len(SCENARIO)}: "{expected}"')
        try:
            ok = _run_ptt_once(pub, f"발화 {idx}/{len(SCENARIO)}")
        except KeyboardInterrupt:
            print("\n[중단됨]")
            pub.destroy_node()
            rclpy.shutdown()
            return 0
        if not ok:
            continue

    elapsed = time.monotonic() - started
    print(f"\n=== 시나리오 5 발화 완료 (총 {elapsed:.1f}s 소요) ===")
    print("voice_stack 로그에서 STT transcript / LLM dispatch / TTS")
    print("응답을 확인하여 STT 정확도, tool 분류, 자연 응답 흐름을 검증하세요.")
    print()
    print("핵심 점검 (시연 시나리오 v7):")
    print("  - 발화 1: list_waypoints — 옵션 정보 조회 (confirm 생략)")
    print("  - 발화 2: save_program(name='X', source='A', target='B',")
    print("           home_waypoint='home',           # 룰 HWD")
    print("           grip_width_mm=37.5, release_width_mm=55.0)  # 룰 GRIPPER DEFAULT")
    print("           LLM 자연 제안 '그리퍼 디폴트로 진행할까요?' (룰 NEXT-FLOW)")
    print("  - 발화 3: confirm → run_program(repeat_count=5)  # N회 반복은 confirm 유지")
    print("  - 발화 4: move_to_pose(reference_frame='tool', motion_type='LIN',")
    print("           position_mm.z=50)               # 룰 CSR — confirm 생략")
    print("           + 첫 자연어 방향 발화 → base 매핑 1회 안내 (룰 DG)")
    print("  - 발화 5: move_to_pose(reference_frame='base', motion_type='PTP',")
    print("           position_mm.y=-100)             # 'movej'→PTP, '오른쪽'→-Y")
    print("           + 두 번째 자연어 방향 → 안내 생략 (룰 DG CONVERSATION MEMORY)")

    if not always_on:
        pub.destroy_node()
        rclpy.shutdown()
        return 0

    # ── Free conversation 모드 ──────────────────────────────────────────
    print("\n" + "=" * 70)
    print("Free conversation 모드 진입 — 자유 발화 추가")
    print("=" * 70)
    print(f"종료 키워드: {', '.join(repr(k) for k in TERMINATION_KEYWORDS)}")
    print("Ctrl+C로 즉시 중단도 가능.")

    listener = _TerminationListener(pub, TERMINATION_KEYWORDS)
    spin_thread = threading.Thread(
        target=rclpy.spin, args=(pub,), name="ptt_spin", daemon=True,
    )
    spin_thread.start()

    free_idx = len(SCENARIO)
    try:
        while not listener.stopped:
            free_idx += 1
            try:
                _run_ptt_once(pub, f"발화 {free_idx} (free)")
            except KeyboardInterrupt:
                print("\n[Ctrl+C로 중단]")
                break
            # transcript subscriber가 종료 키워드 매칭하기까지 STT/LLM 응답
            # 시간이 필요. 짧은 polling sleep로 다음 iter 진입 직전 stop 확인.
            for _ in range(20):  # 약 2초 대기
                if listener.stopped:
                    break
                time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n[Ctrl+C로 중단]")

    total_elapsed = time.monotonic() - started
    free_count = free_idx - len(SCENARIO)
    print(
        f"\n=== Free conversation 종료 "
        f"(추가 {free_count} 발화, 누적 {total_elapsed:.1f}s 소요) ==="
    )

    pub.destroy_node()
    rclpy.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
