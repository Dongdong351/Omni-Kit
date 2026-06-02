"""phase2_mvp.launch.py — Mock-driver 백엔드 통합 (v4 티칭 e2e 검증용).

실 로봇 하드웨어 없이 마이크 → STT → LLM(MockToolClient) → TTS 경로를
검증한다. 사용자 발화 driver는 별도 — test/phase2_mvp_e2e.py가 11 발화
walkthrough harness를 제공한다.

Phase 1과의 차이:
  - 실 robot driver / onrobot / moveit / slot_runner / sentinel 모두 제외
  - mock_driver 기본값 true (MockToolClient가 18개 tool에 대해 canned
    response를 반환)
  - greeting 텍스트는 llm_agent_node가 가진 기본값 사용
    ("안녕하세요. UR5 티칭 모드 준비 완료.")

Sub-launches (병렬):
  1. stt_node        — faster-whisper large-v3-turbo
  2. llm_agent_node  — Sonnet 4.5 + MockToolClient
  3. tts_node        — edge-tts ko-KR-SunHiNeural

audio_stub은 launch에 포함하지 않는다. audio_stub_publisher는 1회 발화 후
종료되는 single-shot 설계라 launch에 포함하면 첫 발화 후 종료된다. 11회
walkthrough는 별도 harness(test/phase2_mvp_e2e.py)가 audio_stub_publisher
헬퍼를 import하여 driver한다.

사용:
  # 터미널 1
  ros2 launch ur5_voice_app phase2_mvp.launch.py
  # 터미널 2
  python3 omni_kit/src/apps/ur5_voice_app/test/phase2_mvp_e2e.py

Args:
  mock_driver       LLM_AGENT_MOCK_DRIVER 환경변수 (기본 true).
                    false로 두면 RealToolClient가 활성화되며 srv 미연결 시
                    graceful False로 동작한다.
  tts_voice         edge-tts 음성 (기본 ko-KR-SunHiNeural).
  tts_rate          edge-tts 속도 (기본 +0%).
  log_level         rclpy 로그 레벨 (기본 info).
  use_stt           STT 사용 여부 (기본 true). false로 두면 transcript를
                    /voice/transcript에 직접 publish하는 스모크 테스트가 가능.
"""

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    SetEnvironmentVariable,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    mock_driver = LaunchConfiguration("mock_driver")
    tts_voice = LaunchConfiguration("tts_voice")
    tts_rate = LaunchConfiguration("tts_rate")
    log_level = LaunchConfiguration("log_level")
    use_stt = LaunchConfiguration("use_stt")

    declare_args = [
        DeclareLaunchArgument(
            "mock_driver", default_value="true",
            description=(
                "LLM_AGENT_MOCK_DRIVER 환경변수. true(기본)는 MockToolClient를 "
                "사용해 18개 tool에 대해 canned response를 반환한다. false로 "
                "두면 RealToolClient가 활성화되며 ur5_ext_control srv 미연결 시 "
                "graceful False로 동작한다."
            ),
        ),
        DeclareLaunchArgument(
            "tts_voice", default_value="ko-KR-SunHiNeural",
            description="edge-tts 음성 ID (Phase 1 검증 통과: SunHi).",
        ),
        DeclareLaunchArgument(
            "tts_rate", default_value="+0%",
            description="edge-tts 속도 (예: '+10%').",
        ),
        DeclareLaunchArgument(
            "log_level", default_value="info",
            description="rclpy 로그 레벨.",
        ),
        DeclareLaunchArgument(
            "use_stt", default_value="true",
            description=(
                "false로 두면 stt_node를 띄우지 않는다. /voice/transcript를 "
                "ros2 topic pub으로 직접 입력하는 스크립트형 스모크 테스트에 유용."
            ),
        ),
    ]

    set_mock_env = SetEnvironmentVariable(
        name="LLM_AGENT_MOCK_DRIVER", value=mock_driver,
    )

    voice_stack = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare("ur5_voice_app"), "launch", "voice_stack.launch.py",
            ]),
        ]),
        launch_arguments={
            "tts_voice": tts_voice,
            "tts_rate": tts_rate,
            "log_level": log_level,
            "use_stt": use_stt,
        }.items(),
    )

    return LaunchDescription([
        *declare_args,
        set_mock_env,
        voice_stack,
    ])
