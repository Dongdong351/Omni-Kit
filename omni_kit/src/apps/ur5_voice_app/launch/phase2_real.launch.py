"""phase2_real.launch.py — 실 로봇 + voice stack 통합 (v4 티칭 모드).

ur5_ext_control bringup(UR Driver + MoveIt2 Pilz + ext_control_node) 위에
OnRobot 그리퍼 서비스와 음성 stack(STT + LLM + TTS)을 얹은 단일 launch.
Phase 1의 phase1_mvp.launch.py 패턴을 따르되 TASK-1 결과 정합으로 갱신:
slot_runner는 폐기되었고 ext_control srv 흐름이 진입점이다.

Sub-launches (spawn 순서):
  1. ur5_ext_control/launch/bringup.launch.py
       UR Driver(External Control) + MoveIt2 Pilz + ext_control_node.
       9 srv (/ur5/ext/*) + /ur5/move_to_pose action 노출.
  2. onrobot_gripper_service/launch/onrobot_with_service.launch.py (+2s 지연)
       OnRobot driver + /ur5/set_gripper srv 서버.
  3. auto_recover (default true, +auto_recover_delay_s 후 — default 15s)
       /ur5/ext/recover std_srvs/srv/Trigger 호출 — 펜던트 ▶ Play 우회
       자동화. 3회 retry. 성공 시 robot_program_running=true 전이로
       sentinel 자동 exit → voice_stack spawn. 실패 시 launch 그대로,
       사용자가 펜던트 ▶ Play로 fallback.
  4. joint_state_sentinel
       펜던트 ▶ Play 또는 auto_recover 성공 대기.
       /io_and_status_controller/robot_program_running이 True가 될 때까지
       무한 대기 + 20s 경고. true 전이 시 종료.
  5. voice_stack.launch.py
       sentinel 종료 + voice_stack_delay(기본 8s) 뒤 spawn.
       LLM_AGENT_MOCK_DRIVER 환경변수 mock_driver 인자로 제어.

사용:
  ros2 launch ur5_voice_app phase2_real.launch.py
  # 펜던트에서 External Control 프로그램 ▶ Play
  # voice_stack 진입 후 첫 발화 (5분 안 — T-17 idle timeout 회피)

network IP 4-tier 해석 (Phase 1과 동일):
  1. CLI:    config_profile:=<name>          → <config_dir>/<name>.yaml
  2. ENV:    VOICE_ROBOT_PROFILE=<name>      → <config_dir>/<name>.yaml
  3. AUTO:   PC IP (192.168.1.0/24) 매치     → 매치되는 yaml의 pc.ip_cidr
  4. FALL:   sample.yaml                      (warn — per-user yaml 추가 권장)

CLI override가 가능하다 — robot_ip / compute_box_ip에 비어있지 않은 값을
넣으면 yaml 값을 덮어쓴다 (디버깅용 1회 사용).

Args:
  config_profile        network yaml profile 이름 (확장자 제외).
                        비어있으면 auto-detect.
  robot_ip              UR5 IP. 비어있으면 yaml에서 로드.
  compute_box_ip        OnRobot Compute Box IP. 비어있으면 yaml에서 로드.
                        bringup의 robot_ip와 다른 의미라 인자명 분리(T-20 회피).
  gripper_type          OnRobot 모델 (default 2fg7).
  ur_type               UR 시리즈 (default ur5).
  mock_driver           LLM_AGENT_MOCK_DRIVER 환경변수 (default false).
                        true로 두면 RealToolClient 대신 MockToolClient 사용.
  voice_stack_delay     sentinel 종료 후 voice_stack까지 추가 지연 (default 8.0).
  pendant_warn_timeout  sentinel 경고 임계 (default 20.0). 절대 fail하지 않음.
  launch_rviz           MoveIt RViz 활성 (default false — 시연 화면 깔끔).
  moveit_joint_limits_file  bringup에 전달 (default joint_limits_tight.yaml).
  use_fake_hardware     bringup에 전달 (default false).
  auto_recover          bringup 안정화 후 /ur5/ext/recover std_srvs/srv/Trigger
                        를 자동 호출 — 펜던트 ▶ Play 우회 자동화 (default
                        true). 3회 retry. 성공 시 robot_program_running=true
                        전이로 sentinel 자동 exit. 호출 실패 시 launch 그대로
                        진행하므로 사용자가 펜던트 ▶ Play로 fallback 가능.
  auto_recover_delay_s  bringup spawn 후 recover() 호출까지 대기(s). default
                        15.0 — UR Driver / MoveIt2 / ext_control_node 안정화
                        시간 확보.
"""

import glob
import os
import subprocess

import yaml
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    LogInfo,
    OpaqueFunction,
    RegisterEventHandler,
    SetEnvironmentVariable,
    SetLaunchConfiguration,
    TimerAction,
)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


_LAN_PREFIX = "192.168.1."   # 실험실 컨벤션. 서브넷 변경 시 본 상수 갱신.


# ─────────────────────────────────────────────────────────────────────────
# Network yaml resolution — Phase 1과 동일 4-tier 흐름.
# 동일 함수를 phase1_mvp / phase2_real에 복사하여 둔다 (중복 허용).
# 추후 공통 모듈 추출 시점은 별도 리팩터 commit.
# ─────────────────────────────────────────────────────────────────────────
def _detect_pc_ips():
    """현재 PC의 192.168.1.0/24 서브넷 IP 목록.

    `hostname -I`는 인터페이스별 IP를 공백 구분으로 출력한다. prefix 필터로
    docker0 / br-* / Wi-Fi를 자동 제외한다.
    """
    try:
        result = subprocess.run(
            ["hostname", "-I"],
            capture_output=True, text=True, timeout=2, check=False,
        )
    except Exception:
        return []
    return [ip for ip in result.stdout.split() if ip.startswith(_LAN_PREFIX)]


def _resolve_config_dir():
    """<ws>/omni_kit/config/network/ 위치 결정.

    network yaml은 패키지 내부가 아니라 워크스페이스 레벨에 둔다 (팀 공유
    설정). --symlink-install이 표준 빌드 플래그이므로 launch 파일의 install
    경로가 source 트리로 symlink되어 realpath(__file__)로 source 위치를 복원
    가능하다.

    1. VOICE_ROBOT_CONFIG_DIR 환경변수 (override — 디버그/테스트 주입)
    2. <ws>/omni_kit/config/network/ — realpath(__file__) 기준
    """
    env_dir = os.environ.get("VOICE_ROBOT_CONFIG_DIR", "").strip()
    if env_dir:
        return env_dir, "VOICE_ROBOT_CONFIG_DIR env"
    launch_src = os.path.realpath(__file__)
    pkg_src = os.path.dirname(os.path.dirname(launch_src))
    omni_kit_dir = os.path.abspath(os.path.join(pkg_src, "..", "..", ".."))
    return os.path.join(omni_kit_dir, "config", "network"), "source tree (symlink-install)"


def _select_yaml(context, config_dir):
    """4-tier yaml 선택. (yaml_path, source_label, [warnings]) 반환."""
    warnings = []

    cli_profile = LaunchConfiguration("config_profile").perform(context).strip()
    if cli_profile:
        path = os.path.join(config_dir, f"{cli_profile}.yaml")
        if os.path.isfile(path):
            return path, f"CLI config_profile={cli_profile}", warnings
        warnings.append(
            f"CLI config_profile={cli_profile!r}: {path} not found — "
            f"falling through to env / auto-detect"
        )

    env_profile = os.environ.get("VOICE_ROBOT_PROFILE", "").strip()
    if env_profile:
        path = os.path.join(config_dir, f"{env_profile}.yaml")
        if os.path.isfile(path):
            return path, f"VOICE_ROBOT_PROFILE={env_profile}", warnings
        warnings.append(
            f"VOICE_ROBOT_PROFILE={env_profile!r}: {path} not found — "
            f"falling through to auto-detect"
        )

    pc_ips = _detect_pc_ips()
    matches = []
    for path in sorted(glob.glob(os.path.join(config_dir, "*.yaml"))):
        if os.path.basename(path) == "sample.yaml":
            continue
        try:
            with open(path) as f:
                cfg = yaml.safe_load(f) or {}
        except Exception as e:
            warnings.append(f"failed to parse {path}: {e}")
            continue
        ip_cidr = ((cfg.get("pc") or {}).get("ip_cidr") or "").strip()
        ip = ip_cidr.split("/")[0]
        if ip and ip in pc_ips:
            matches.append(path)

    if len(matches) == 1:
        return (
            matches[0],
            f"PC IP auto-detect (PC IPs: {pc_ips})",
            warnings,
        )
    if len(matches) > 1:
        names = [os.path.basename(p) for p in matches]
        warnings.append(
            f"PC IP auto-detect matched {len(matches)} yamls {names} — "
            f"using first ({names[0]}). Verify yaml pc.ip_cidr correctness."
        )
        return (
            matches[0],
            f"PC IP auto-detect (PC IPs: {pc_ips}, multi-match)",
            warnings,
        )

    warnings.append(
        f"no yaml matched PC IPs {pc_ips} — falling back to sample.yaml. "
        f"Add a per-user yaml under {config_dir}/ to silence this warning."
    )
    return os.path.join(config_dir, "sample.yaml"), "sample.yaml fallback", warnings


def _load_network_config(context, *args, **kwargs):
    config_dir, dir_source = _resolve_config_dir()
    if not os.path.isdir(config_dir):
        raise RuntimeError(
            f"network config dir not found: {config_dir} ({dir_source}). "
            f"Set VOICE_ROBOT_CONFIG_DIR or rebuild ur5_voice_app."
        )

    yaml_path, source, warnings = _select_yaml(context, config_dir)
    if not os.path.isfile(yaml_path):
        raise RuntimeError(
            f"selected yaml does not exist: {yaml_path} ({source}). "
            f"sample.yaml may be missing — rebuild ur5_voice_app."
        )

    with open(yaml_path) as f:
        cfg = yaml.safe_load(f) or {}

    robot_ip_yaml = ((cfg.get("robot_controller") or {}).get("ip") or "").strip()
    compute_box_ip_yaml = ((cfg.get("gripper") or {}).get("compute_box_ip") or "").strip()
    if not robot_ip_yaml or not compute_box_ip_yaml:
        raise RuntimeError(
            f"yaml {yaml_path} missing required keys: "
            f"robot_controller.ip={robot_ip_yaml!r}, "
            f"gripper.compute_box_ip={compute_box_ip_yaml!r}"
        )

    actions = [
        LogInfo(msg=f"[network] config dir: {config_dir} ({dir_source})"),
        LogInfo(msg=f"[network] config: {yaml_path} ({source})"),
    ]
    for w in warnings:
        actions.append(LogInfo(msg=f"[network] WARN: {w}"))

    cli_robot_ip = LaunchConfiguration("robot_ip").perform(context).strip()
    if cli_robot_ip:
        actions.append(LogInfo(
            msg=f"[network] robot_ip := {cli_robot_ip} (CLI override; "
                f"yaml had {robot_ip_yaml})",
        ))
    else:
        actions.append(SetLaunchConfiguration("robot_ip", robot_ip_yaml))
        actions.append(LogInfo(msg=f"[network] robot_ip := {robot_ip_yaml} (yaml)"))

    cli_compute_box_ip = LaunchConfiguration("compute_box_ip").perform(context).strip()
    if cli_compute_box_ip:
        actions.append(LogInfo(
            msg=f"[network] compute_box_ip := {cli_compute_box_ip} (CLI override; "
                f"yaml had {compute_box_ip_yaml})",
        ))
    else:
        actions.append(SetLaunchConfiguration("compute_box_ip", compute_box_ip_yaml))
        actions.append(LogInfo(
            msg=f"[network] compute_box_ip := {compute_box_ip_yaml} (yaml)",
        ))

    return actions


# ─────────────────────────────────────────────────────────────────────────
# Launch description
# ─────────────────────────────────────────────────────────────────────────
def generate_launch_description():
    robot_ip = LaunchConfiguration("robot_ip")
    compute_box_ip = LaunchConfiguration("compute_box_ip")
    gripper_type = LaunchConfiguration("gripper_type")
    ur_type = LaunchConfiguration("ur_type")
    mock_driver = LaunchConfiguration("mock_driver")
    voice_stack_delay = LaunchConfiguration("voice_stack_delay")
    pendant_warn_timeout = LaunchConfiguration("pendant_warn_timeout")
    launch_rviz = LaunchConfiguration("launch_rviz")
    moveit_joint_limits_file = LaunchConfiguration("moveit_joint_limits_file")
    use_fake_hardware = LaunchConfiguration("use_fake_hardware")
    auto_recover = LaunchConfiguration("auto_recover")
    auto_recover_delay_s = LaunchConfiguration("auto_recover_delay_s")

    declare_args = [
        DeclareLaunchArgument(
            "config_profile", default_value="",
            description=(
                "Network yaml profile 이름 (확장자 제외). 비어있으면 "
                "auto-detect: VOICE_ROBOT_PROFILE env → PC IP "
                "192.168.1.0/24 매치 → sample.yaml fallback."
            ),
        ),
        DeclareLaunchArgument(
            "robot_ip", default_value="",
            description=(
                "UR5 IP. 비어있으면(default) yaml에서 로드. 비어있지 않으면 "
                "yaml 값을 덮어쓴다 (1회 디버그용)."
            ),
        ),
        DeclareLaunchArgument(
            "compute_box_ip", default_value="",
            description=(
                "OnRobot Compute Box IP (Modbus TCP). 비어있으면 yaml에서 "
                "로드. bringup의 robot_ip와 다른 의미라 인자명 분리 — "
                "분리하지 않으면 IncludeLaunchDescription의 부모 namespace "
                "상속으로 onrobot이 UR IP에 Modbus 연결을 시도한다(T-20 함정)."
            ),
        ),
        DeclareLaunchArgument(
            "gripper_type", default_value="2fg7",
            description="OnRobot 그리퍼 모델 (onrobot_driver 인자).",
        ),
        DeclareLaunchArgument(
            "ur_type", default_value="ur5",
            description="UR 시리즈 (bringup 인자).",
        ),
        DeclareLaunchArgument(
            "mock_driver", default_value="false",
            description=(
                "LLM_AGENT_MOCK_DRIVER 환경변수. false(default)는 "
                "RealToolClient를 사용해 실 srv/action을 호출한다. true는 "
                "MockToolClient로 canned response만 반환 (디버깅 회피용)."
            ),
        ),
        DeclareLaunchArgument(
            "voice_stack_delay", default_value="8.0",
            description=(
                "joint_state_sentinel 종료 후 voice_stack을 띄우기 전 추가 "
                "지연(s). MoveIt2 + ext_control_node + onrobot_driver가 "
                "ready되는 시간을 보장."
            ),
        ),
        DeclareLaunchArgument(
            "pendant_warn_timeout", default_value="20.0",
            description=(
                "/io_and_status_controller/robot_program_running이 True로 "
                "전이될 때까지 sentinel이 대기하는 시간(s). 임계 초과 시 "
                "경고만 발생하며 launch는 절대 실패하지 않는다."
            ),
        ),
        DeclareLaunchArgument(
            "launch_rviz", default_value="false",
            description=(
                "MoveIt RViz 활성. 시연 화면을 깔끔히 유지하려고 default "
                "false. 디버깅 시 launch_rviz:=true."
            ),
        ),
        DeclareLaunchArgument(
            "moveit_joint_limits_file", default_value="joint_limits_tight.yaml",
            description="bringup → moveit_pilz의 joint_limits 파일명.",
        ),
        DeclareLaunchArgument(
            "use_fake_hardware", default_value="false",
            description="bringup의 use_fake_hardware (URsim/실로봇 모두 false).",
        ),
        DeclareLaunchArgument(
            "auto_recover", default_value="true",
            description=(
                "bringup 안정화 후 /ur5/ext/recover 자동 호출 — 펜던트 ▶ "
                "Play 우회 자동화 (default true). 3회 retry. 호출 실패 시 "
                "launch 그대로, 사용자가 펜던트 ▶ Play로 fallback."
            ),
        ),
        DeclareLaunchArgument(
            "auto_recover_delay_s", default_value="15.0",
            description=(
                "bringup spawn 후 recover() 호출까지 대기(s). default 15 — "
                "UR Driver / MoveIt2 / ext_control_node 안정화 시간 확보."
            ),
        ),
    ]

    network_config = OpaqueFunction(function=_load_network_config)

    # 1) ur5_ext_control bringup — UR Driver + MoveIt2 + ext_control_node.
    bringup = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare("ur5_ext_control"), "launch", "bringup.launch.py",
            ]),
        ]),
        launch_arguments={
            "robot_ip": robot_ip,
            "ur_type": ur_type,
            "use_fake_hardware": use_fake_hardware,
            "launch_rviz": launch_rviz,
            "moveit_joint_limits_file": moveit_joint_limits_file,
        }.items(),
    )

    # 2) OnRobot driver + SetGripper srv (+2s 지연으로 로그 가독성 확보).
    # robot_ip는 명시 전달 — IncludeLaunchDescription의 부모 namespace 상속이
    # onrobot의 robot_ip 기본값을 덮어쓰지 않도록(T-20 회피).
    onrobot = TimerAction(
        period=2.0,
        actions=[IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("onrobot_gripper_service"),
                    "launch", "onrobot_with_service.launch.py",
                ]),
            ]),
            launch_arguments={
                "gripper_type": gripper_type,
                "robot_ip": compute_box_ip,
            }.items(),
        )],
    )

    # 3) auto_recover — bringup 안정화 후 /ur5/ext/recover 자동 호출.
    # 펜던트 ▶ Play 우회 자동화 (시연 흐름 단순화). 3회 retry — 실패해도
    # exit 0으로 종료해 launch 자체는 그대로 계속 진행. 사용자가 펜던트
    # ▶ Play로 fallback 가능. recover() 성공 시 robot_program_running=true
    # 전이로 sentinel 자동 exit → voice_stack spawn.
    auto_recover_cmd = (
        'for i in 1 2 3; do '
        '  echo "[auto_recover] attempt $i: ros2 service call /ur5/ext/recover"; '
        '  ros2 service call /ur5/ext/recover std_srvs/srv/Trigger "{}" '
        '    && echo "[auto_recover] success on attempt $i" && exit 0; '
        '  echo "[auto_recover] attempt $i failed; retrying in 2s..."; '
        '  sleep 2; '
        'done; '
        'echo "[auto_recover] all 3 attempts failed — fallback to pendant ▶ Play"; '
        'exit 0'
    )
    auto_recover_action = TimerAction(
        period=auto_recover_delay_s,
        actions=[
            ExecuteProcess(
                cmd=["bash", "-c", auto_recover_cmd],
                output="screen",
            ),
        ],
        condition=IfCondition(auto_recover),
    )

    # 4) joint_state_sentinel — 펜던트 ▶ Play 또는 auto_recover 성공 대기.
    sentinel = Node(
        package="ur5_voice_app",
        executable="joint_state_sentinel",
        name="joint_state_sentinel",
        output="screen",
        parameters=[{"warn_timeout_s": pendant_warn_timeout}],
    )

    # 5) voice_stack — sentinel 종료 + voice_stack_delay 후 spawn.
    voice_stack_include = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare("ur5_voice_app"), "launch", "voice_stack.launch.py",
            ]),
        ]),
    )

    voice_stack_after_sentinel = RegisterEventHandler(
        OnProcessExit(
            target_action=sentinel,
            on_exit=[
                SetEnvironmentVariable(
                    name="LLM_AGENT_MOCK_DRIVER", value=mock_driver,
                ),
                TimerAction(
                    period=voice_stack_delay,
                    actions=[voice_stack_include],
                ),
            ],
        )
    )

    return LaunchDescription([
        *declare_args,
        network_config,
        bringup,
        onrobot,
        auto_recover_action,
        sentinel,
        voice_stack_after_sentinel,
    ])
