#!/usr/bin/env python3
"""phase2_mvp_e2e.py — v4 티칭 11 발화 walkthrough harness.

phase2_mvp.launch.py가 실행 중인 상태에서 별도 터미널에서 실행한다.
audio_stub_publisher의 헬퍼를 import하여 11개 발화를 차례대로 마이크 캡처 +
publish + STT/LLM/TTS 응답 대기 흐름으로 walk through한다.

사용:
    # 터미널 1
    ros2 launch ur5_voice_app phase2_mvp.launch.py
    # 터미널 2
    python3 omni_kit/src/apps/ur5_voice_app/test/phase2_mvp_e2e.py

각 발화마다:
    Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료
    TTS 응답을 들으면 다음 발화로 진입.

phase2_mvp.launch.py의 mock_driver 기본값이 true이므로 motion-bearing tool
(set_freedrive, save_waypoint, compose_program, run_program 등)이 srv 호출
없이 canned response만 반환한다. 본 harness는 STT 인식, LLM tool 분류,
자연 응답 흐름을 검증하기 위한 것이며 실 모션은 발생하지 않는다.

검증 항목:
    1. STT 인식 정확도 — voice_stack 로그의 transcript 본문
    2. LLM tool 분류 정합 — [MOCK] dispatch 라인의 tool name + args
    3. AC-2 latency — transcript → LLM 응답까지의 e2e 시간
    4. 자연 응답 흐름 — TTS speak 본문이 시나리오 의도에 맞게 생성되는지
"""

from __future__ import annotations

import sys
import time

# audio_stub_publisher 헬퍼 직접 import — stt_node가 colcon 빌드된 상태여야 함.
# voice_stack에서 띄우는 stt_node와 별도로 publisher 인스턴스만 활용한다.
import rclpy
from stt_node.audio_stub_publisher import (
    SAMPLE_RATE_HZ,
    AudioStubPublisher,
    _record_with_parecord,
)


SCENARIO: list[str] = [
    "프리드라이브 켜줘",
    "여기가 A 좌표야. 저장해줘.",
    "A를 1번으로 저장해줘.",
    "A에서 파지하는 게 서브잡 1번이야.",
    "위로 5cm 올리는 게 서브잡 2번이야.",
    "오른쪽으로 3cm 가는 게 서브잡 3번이야.",
    "아래로 10cm 가는 게 서브잡 4번이야.",
    "A 좌표 기준 비전 보정이 서브잡 5번이야.",
    "안전하게 내려놓는 게 서브잡 6번이야.",
    "서브잡 1번부터 6번까지 종합해서 pickplace로 저장해줘.",
    "pickplace 프로그램 1번 실행해줘.",
]


def main() -> int:
    rclpy.init()
    pub = AudioStubPublisher("/audio/utterance")

    print("\n" + "=" * 70)
    print("v4 티칭 11 발화 walkthrough — phase2_mvp 마이크 e2e")
    print("=" * 70)
    print("\n각 발화마다:")
    print("  Enter ▶ 녹음 시작 / 발화 / Enter ▶ 녹음 종료")
    print("  TTS 응답을 들은 후 다음 발화로 진입 (대략 5~15초 소요).")
    print("  중단은 Ctrl+C. mock_driver=true이므로 confirm은 자동 승인됩니다.")
    print()

    started = time.monotonic()
    for idx, expected in enumerate(SCENARIO, start=1):
        print(f"\n--- 발화 {idx}/{len(SCENARIO)} ---")
        print(f'기대 발화: "{expected}"')
        try:
            pcm = _record_with_parecord(source=None, duration_s=None)
        except KeyboardInterrupt:
            print("\n[중단됨]")
            break
        if pcm.size == 0:
            print("[stub] 녹음된 샘플이 없습니다 — 다시 시도하세요.")
            continue
        pub.publish_pcm(pcm)
        duration = pcm.size / SAMPLE_RATE_HZ
        print(f"[stub] 발화 {idx} 송출 완료 ({duration:.2f}s) — TTS 응답 대기")

    elapsed = time.monotonic() - started
    print(f"\n=== 시나리오 완료 (총 {elapsed:.1f}s 소요) ===")
    print("voice_stack 로그에서 STT transcript / LLM [MOCK] dispatch / TTS")
    print("응답을 확인하여 STT 정확도, tool 분류, 자연 응답 흐름을 검증하세요.")

    pub.destroy_node()
    rclpy.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
