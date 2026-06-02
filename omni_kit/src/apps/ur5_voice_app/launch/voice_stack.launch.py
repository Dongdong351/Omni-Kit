"""voice_stack.launch.py — voice 트랙(stt + llm + tts) 통합 launch.

손동완 ur5 트랙(URSim/UR Driver/MoveIt/onrobot/slot_runner)과 분리.
사용자가 두 stack을 각각 띄움 — 통합 흐름은 토픽으로 (`/voice/transcript`,
`/tts/text`, `/ur5_command`).

사용 예:
  # 터미널 1: 손동완 트랙 (시뮬 또는 실기)
  ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic
  # (+ ur_control / ur_moveit / onrobot 별도 launch — 손동완 README 참조)

  # 터미널 2: voice 트랙 (본 launch)
  ros2 launch ur5_voice_app voice_stack.launch.py use_stt:=true use_audio_gateway:=false log_level:=info

  # 터미널 3: 마이크 발화 (실시연) 또는 stub publisher (스모크)
  ros2 run stt_node audio_stub --mic
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


# stt_node's typed ROS params (bool / int) cannot accept an empty string from
# launch — ROS2 would reject the override. So we resolve LaunchConfiguration
# values inside an OpaqueFunction and only inject non-empty ones, after
# coercing to the param's declared type. Env vars (`STT_*`) are the single
# override layer read by stt_node at declare time; launch args here are an
# optional extra layer that wins when explicitly set on the command line.
_STT_BOOL_PARAMS = (
    "vad_filter",
    "condition_on_previous_text",
    "without_timestamps",
)
_STT_INT_PARAMS = ("beam_size", "cpu_threads")
_STT_STR_PARAMS = ("model", "device", "compute_type", "language",
                   "initial_prompt", "hotwords")


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in ("true", "1", "yes", "on")


def _build_stt_overrides(context) -> dict:
    """Resolve launch args; return only non-empty overrides, type-coerced."""
    out: dict = {}
    for name in _STT_STR_PARAMS:
        val = LaunchConfiguration(f"stt_{name}").perform(context).strip()
        if val:
            out[name] = val
    for name in _STT_INT_PARAMS:
        val = LaunchConfiguration(f"stt_{name}").perform(context).strip()
        if val:
            try:
                out[name] = int(val)
            except ValueError:
                pass
    for name in _STT_BOOL_PARAMS:
        val = LaunchConfiguration(f"stt_{name}").perform(context).strip()
        if val:
            out[name] = _parse_bool(val)
    return out


def _spawn_stt(context, *args, **kwargs):
    from launch.conditions import IfCondition

    transcript_topic = LaunchConfiguration("transcript_topic")
    audio_topic = LaunchConfiguration("audio_topic")
    log_level = LaunchConfiguration("log_level")
    use_stt = LaunchConfiguration("use_stt")

    params = {
        "audio_topic": audio_topic,
        "transcript_topic": transcript_topic,
    }
    params.update(_build_stt_overrides(context))

    return [Node(
        package="stt_node",
        executable="stt_node",
        name="stt_node",
        output="screen",
        arguments=["--ros-args", "--log-level", log_level],
        parameters=[params],
        condition=IfCondition(use_stt),
    )]


def generate_launch_description():
    transcript_topic = LaunchConfiguration("transcript_topic")
    audio_topic = LaunchConfiguration("audio_topic")
    tts_voice = LaunchConfiguration("tts_voice")
    tts_rate = LaunchConfiguration("tts_rate")
    log_level = LaunchConfiguration("log_level")
    use_audio_gateway = LaunchConfiguration("use_audio_gateway")
    audio_source = LaunchConfiguration("audio_source")
    speech_threshold = LaunchConfiguration("speech_threshold")
    min_silence_duration_ms = LaunchConfiguration("min_silence_duration_ms")

    return LaunchDescription([
        DeclareLaunchArgument(
            "transcript_topic", default_value="/voice/transcript",
            description="STT → LLM transcript topic (voice_robot_interfaces/Utterance)",
        ),
        DeclareLaunchArgument(
            "audio_topic", default_value="/audio/utterance",
            description="audio_gateway → STT raw int16 PCM topic (std_msgs/UInt8MultiArray, D-20)",
        ),
        DeclareLaunchArgument(
            "tts_voice", default_value="ko-KR-SunHiNeural",
            description="edge-tts voice id (P1 검증 통과: SunHi, 1번/2번 발음 명료)",
        ),
        DeclareLaunchArgument(
            "tts_rate", default_value="+0%",
            description="edge-tts speaking rate (e.g. '+10%')",
        ),
        DeclareLaunchArgument(
            "log_level", default_value="info",
            description="rclpy log level for all voice nodes",
        ),
        DeclareLaunchArgument(
            "use_stt", default_value="true",
            description=(
                "Set to 'false' to skip stt_node — useful when feeding "
                "/voice/transcript directly with `ros2 topic pub` for "
                "scripted smoke tests (no microphone needed)."
            ),
        ),
        DeclareLaunchArgument(
            "use_audio_gateway", default_value="true",
            description=(
                "Set to 'false' to skip audio_gateway — useful when feeding "
                "/audio/utterance directly with audio_stub_publisher for "
                "WAV-based smoke tests (no live mic VAD needed)."
            ),
        ),
        DeclareLaunchArgument(
            "audio_source", default_value="@DEFAULT_SOURCE@",
            description=(
                "PulseAudio source for parecord. '@DEFAULT_SOURCE@' follows "
                "the system default (wired headset mic per D-07). Override "
                "with a source name (e.g. 'alsa_input.usb-...') for "
                "a specific device."
            ),
        ),
        DeclareLaunchArgument(
            "speech_threshold", default_value="0.5",
            description="Silero VAD speech probability threshold (0.0-1.0).",
        ),
        DeclareLaunchArgument(
            "min_silence_duration_ms", default_value="800",
            description=(
                "Trailing silence required to finalize an utterance (ms). "
                "Larger = more patient (catches mid-utterance pauses), "
                "smaller = snappier endpoint."
            ),
        ),
        # ---- stt_node model/runtime params (all default to empty = no override) ----
        DeclareLaunchArgument(
            "stt_model", default_value="",
            description="WhisperModel name/path. Empty = use stt_node default (env STT_MODEL or 'large-v3-turbo').",
        ),
        DeclareLaunchArgument(
            "stt_device", default_value="",
            description="cuda | cpu | auto. Empty = stt_node default (env STT_DEVICE or 'cuda').",
        ),
        DeclareLaunchArgument(
            "stt_compute_type", default_value="",
            description="float16 | int8_float16 | int8 | float32. Empty = stt_node default (env STT_COMPUTE_TYPE or 'float16').",
        ),
        DeclareLaunchArgument(
            "stt_language", default_value="",
            description="Forced language code (e.g. 'ko'). Empty = stt_node default (env STT_LANGUAGE or 'ko').",
        ),
        DeclareLaunchArgument(
            "stt_beam_size", default_value="",
            description="Beam search width. Empty = stt_node default (env STT_BEAM_SIZE or 5).",
        ),
        DeclareLaunchArgument(
            "stt_vad_filter", default_value="",
            description="Silero VAD pre-filter on/off. Empty = stt_node default (env STT_VAD_FILTER or true).",
        ),
        DeclareLaunchArgument(
            "stt_cpu_threads", default_value="",
            description="CT2 cpu_threads (0 = library default). Empty = stt_node default (env STT_CPU_THREADS or 0).",
        ),
        DeclareLaunchArgument(
            "stt_condition_on_previous_text", default_value="",
            description="Carry prior-text context across utterances. Empty = stt_node default (env STT_CONDITION_ON_PREVIOUS_TEXT or true).",
        ),
        DeclareLaunchArgument(
            "stt_without_timestamps", default_value="",
            description="Skip segment timestamps for ~5-10% speedup. Empty = stt_node default (env STT_WITHOUT_TIMESTAMPS or false).",
        ),
        DeclareLaunchArgument(
            "stt_initial_prompt", default_value="",
            description=(
                "Whisper initial_prompt 도메인 키워드 prime. Empty = stt_node "
                "default (env STT_INITIAL_PROMPT or 시연 도메인 사전). 빈 string "
                "param으로 set하면 prime 끄기."
            ),
        ),
        DeclareLaunchArgument(
            "stt_hotwords", default_value="",
            description=(
                "Whisper hotwords boost (space-separated). Empty = stt_node "
                "default (env STT_HOTWORDS or 도메인 핵심 단어 list). 한영 "
                "혼합 발화 인식률 보강."
            ),
        ),

        GroupAction([
            Node(
                package="audio_gateway",
                executable="audio_gateway",
                name="audio_gateway",
                output="screen",
                arguments=["--ros-args", "--log-level", log_level],
                parameters=[{
                    "output_topic": audio_topic,
                    "audio_source": ParameterValue(
                        audio_source, value_type=str,
                    ),
                    "speech_threshold": ParameterValue(
                        speech_threshold, value_type=float,
                    ),
                    "min_silence_duration_ms": ParameterValue(
                        min_silence_duration_ms, value_type=int,
                    ),
                }],
                condition=IfCondition(use_audio_gateway),
            ),
            OpaqueFunction(function=_spawn_stt),
            Node(
                package="llm_agent",
                executable="llm_agent_node",
                name="llm_agent_node",
                output="screen",
                arguments=["--ros-args", "--log-level", log_level],
                parameters=[{
                    "transcript_topic": transcript_topic,
                }],
            ),
            Node(
                package="tts_node",
                executable="tts_node",
                name="tts_node",
                output="screen",
                arguments=["--ros-args", "--log-level", log_level],
                parameters=[{
                    "voice": tts_voice,
                    "rate": tts_rate,
                }],
            ),
        ]),
    ])
