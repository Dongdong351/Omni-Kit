#!/usr/bin/env python3
"""phase2_demo_e2e.py — 시연 시나리오 v6 walkthrough harness.

phase2_mvp.launch.py(또는 phase2_real.launch.py)가 실행 중인 상태에서 별도
터미널에서 실행한다. audio_stub_publisher의 헬퍼를 import하여 시나리오 1
(5 발화) + 시나리오 2 (2 발화) 총 7 발화를 차례대로 마이크 캡처 + publish +
STT/LLM/TTS 응답 대기 흐름으로 walk through한다.

기본(PTT only): 7 발화 walkthrough 종료 후 자동 종료.

Free conversation 모드(시연 시나리오 v6 피드백 3): PHASE2_DEMO_ALWAYS_ON=true
환경변수로 활성화. 7 발화 walkthrough 종료 후 자동 종료하지 않고 무한 PTT
loop 진입 — 사용자가 자유롭게 추가 발화 가능. 종료 트리거:
  - "종료해 / 끝내 / 그만하자 / 끝낼게" 발화 (transcript subscriber 매칭)
  - Ctrl+C

VAD는 도입하지 않음 — 매 iteration마다 사용자가 Enter→발화→Enter로 PTT
입력 (시나리오 v6 결정 사항: PR 스코프 단순 유지).

사용:
    # 터미널 1
    ros2 launch ur5_voice_app phase2_mvp.launch.py        # mock 회귀
    # 또는
    ros2 launch ur5_voice_app phase2_real.launch.py       # 실 로봇 e2e

    # 터미널 2 — 기본 (7 발화 후 종료)
    python3 omni_kit/src/apps/ur5_voice_app/test/phase2_demo_e2e.py

    # 터미널 2 — free conversation (7 발화 후 자유 발화 추가)
    PHASE2_DEMO_ALWAYS_ON=true \
        python3 omni_kit/src/apps/ur5_voice_app/test/phase2_demo_e2e.py

각 발화마다:
    Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료
    TTS 응답을 들으면 다음 발화로 진입.

phase2_mvp.launch.py의 mock_driver 기본값이 true이므로 motion-bearing tool
(set_freedrive, save_waypoint, save_program, run_program, move_to_pose 등)이
srv 호출 없이 canned response만 반환한다. 본 harness는 STT 인식, LLM tool
분류, system_prompt v4 신규 룰(자동 freedrive off / dwell 안내 / frame-
explicit pose dispatch / SINGULARITY FALLBACK / CONFIRM RESPONSES /
NEXT-FLOW SUGGESTION / GRIPPER DEFAULT VALUES / HOME SAVE FLOW) 정합,
자연 응답 흐름을 검증하기 위한 것이며 실 모션은 mock 환경에서 발생하지 않는다.

검증 항목:
    1. STT 인식 정확도 — voice_stack 로그의 transcript 본문
    2. LLM tool 분류 정합 — [MOCK] dispatch 라인의 tool name + args
       특히 발화 3 직후 set_freedrive(enable=false) 자동 후속 호출 (룰 a),
       발화 4 LLM "그리퍼 파라미터 기본값으로 진행할까요?" 자연 제안 +
       사용자 "디폴트" 응답 → save_program(grip_width_mm=37.5,
                                            release_width_mm=55.0),
       발화 5의 dwell 안내 + confirm 흐름 (룰 d),
       발화 6/7의 move_to_pose(reference_frame=..., motion_type=..., ...) 매핑
    3. AC-2 latency — transcript → LLM 응답까지의 e2e 시간
    4. 자연 응답 흐름 — TTS speak 본문이 시연 시나리오 v6 의도에 맞게 생성

기존 phase2_mvp_e2e.py(11 발화)는 v4 베이스라인 회귀 검증용으로 보존된다.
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
    # ── 시나리오 1 (5 발화) — pickplace 티칭 + 반복 실행 ─────────────────
    "프리드라이브 켜줘",
    "여기가 파지 좌표야. A 점이라고 저장해줘.",
    "여기가 안착 좌표야. B 점이라고 저장해줘.",
    "A에서 source해 B로 target하는 과정을 프로그램 X로 저장해줘.",
    (
        "프로그램 X를 5번 반복 실행해줘. 5번 끝난 뒤 home으로 이동, "
        "매 작업 1회 끝날 때마다 2초 대기 등 안전 장치 부탁해."
    ),
    # ── 시나리오 2 (2 발화) — frame-explicit pose 이동 ────────────────────
    "tool 프레임 기준 z 50mm로 LIN 이동해줘.",
    "base 프레임 기준 x 100, y 0, z 0으로 PTP 해줘.",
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
    print("시연 시나리오 v6 walkthrough — phase2 마이크 e2e")
    print("=" * 70)
    print("\n각 발화마다:")
    print("  Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료")
    print("  TTS 응답을 들은 후 다음 발화로 진입 (대략 5~15초 소요).")
    print("  중단은 Ctrl+C. mock_driver=true이면 confirm은 자동 승인됩니다.")
    if always_on:
        print()
        print("[PHASE2_DEMO_ALWAYS_ON=true] 7 발화 walkthrough 종료 후 free")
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
            # 빈 녹음 — 동일 idx 다시 시도하도록 idx 감소 X (현 idx에서 retry는
            # 본 harness 흐름 단순화 차원에서 하지 않고 다음 idx로 진행).
            continue

    elapsed = time.monotonic() - started
    print(f"\n=== 시나리오 7 발화 완료 (총 {elapsed:.1f}s 소요) ===")
    print("voice_stack 로그에서 STT transcript / LLM dispatch / TTS")
    print("응답을 확인하여 STT 정확도, tool 분류, 자연 응답 흐름을 검증하세요.")
    print()
    print("핵심 점검:")
    print("  - 발화 3 직후 set_freedrive(enable=false) 자동 후속 호출 (룰 a)")
    print("  - 발화 4: '그리퍼 파라미터 기본값으로 진행할까요?' 자연 제안 +")
    print("           '디폴트' 응답 → save_program(grip_width_mm=37.5,")
    print("                                       release_width_mm=55.0)")
    print("  - 발화 5: dwell 미지원 안내 + confirm → run_program(repeat_count=5) (룰 d)")
    print("  - 발화 6: move_to_pose(reference_frame='tool', motion_type='LIN',")
    print("           position_mm.z=50)")
    print("  - 발화 7: move_to_pose(reference_frame='base', motion_type='PTP',")
    print("           position_mm.x=100)")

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
