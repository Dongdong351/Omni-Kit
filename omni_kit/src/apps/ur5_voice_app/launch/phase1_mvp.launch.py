"""phase1_mvp.launch.py — single-launch Phase 1 MVP integration.

Replaces the 6-Terminal D-27 entry procedure with one launch call:

  vsclean
  ros2 launch ur5_voice_app phase1_mvp.launch.py
  # press PolyScope ▶ Play on the pendant (no rush — sentinel waits)
  ros2 run stt_node audio_stub --mic   # in another terminal

Sub-launches (in spawn order):
  1. ur_robot_driver/ur_control.launch.py   (UR Driver — blocks on reverse iface)
  2. onrobot_driver/onrobot.launch.py        (+2s)
  3. ur_moveit_config/ur_moveit.launch.py    (+2s, parallel with onrobot)
  4. ur5_waypoint_controller/slot_runner.launch.py (+6s, command_source=topic)
  5. joint_state_sentinel  (this package, spawned at t=0)
  6. voice_stack.launch.py — fired by OnProcessExit(sentinel) + voice_stack_delay
                              so it lines up with slot_runner Pick Ready.

The sentinel exits as soon as /joint_states publishes for the first time —
i.e. after the user presses PolyScope ▶ Play and UR Driver hooks up. If the
pendant is never pressed the sentinel keeps waiting (warn at 20s, no failure).

LLM ready_greeting (added in Session 8a step 2) fires inside llm_agent_node
once voice_stack comes up — that absorbs LLM cold start and starts the T-17
External Control idle-timeout 5-minute clock for the user's first utterance.

Network IP source — yaml-driven (4-tier priority):
  1. CLI:    config_profile:=<name>          → <config_dir>/<name>.yaml
  2. ENV:    VOICE_ROBOT_PROFILE=<name>      → <config_dir>/<name>.yaml
  3. AUTO:   PC IP (192.168.1.0/24) match    → yaml whose pc.ip_cidr matches
  4. FALL:   sample.yaml                      (warn — add a per-user yaml)

Config dir source:
  1. ENV:    VOICE_ROBOT_CONFIG_DIR (override — debugging / test injection)
  2. SOURCE: <ws>/omni_kit/config/network/, derived from realpath(__file__)
            (relies on --symlink-install — the project's standard build flag)

CLI override of robot_ip / compute_box_ip is still available — pass a
non-empty value and it overrides the yaml-loaded value (for one-shot
debugging without touching yaml).

Args:
  config_profile      Network yaml profile name (filename without .yaml).
                      Empty (default) = auto-detect (env → PC IP → sample).
  robot_ip            UR5 IP. Empty (default) = loaded from yaml. Non-empty
                      overrides yaml (debugging only).
  compute_box_ip      OnRobot Compute Box IP. Same semantics as robot_ip.
  gripper_type        OnRobot gripper model (default 2fg7)
  command_source      slot_runner command source (default topic — STT integration)
  mock_driver         LLM_AGENT_MOCK_DRIVER env (default false)
  voice_stack_delay   extra delay (s) after sentinel exit before voice_stack
                      (default 8.0 — slot_runner Pick Ready transit time)
  pendant_warn_timeout sentinel warn after this many seconds with no
                       robot_program_running=True (default 20.0 — never
                       fails the launch)
"""

import glob
import os
import subprocess

import yaml
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    LogInfo,
    OpaqueFunction,
    RegisterEventHandler,
    SetEnvironmentVariable,
    SetLaunchConfiguration,
    TimerAction,
)
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


_LAN_PREFIX = "192.168.1."   # lab convention; bump here if subnet ever changes


def _detect_pc_ips():
    """List of this PC's IPs in the lab subnet (192.168.1.0/24).

    Uses `hostname -I` — Ubuntu prints all interface IPs space-separated.
    Filtering by prefix automatically skips docker0 / br-* / Wi-Fi.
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
    """Locate <ws>/omni_kit/config/network/.

    Network yamls live at workspace-level (`<ws>/omni_kit/config/network/`),
    not inside this package — they're treated as team-shared lab config.
    Under --symlink-install (the project's standard build flag) this launch
    file's install path symlinks back to the source tree, so realpath(__file__)
    walks back to the source location.

    1. VOICE_ROBOT_CONFIG_DIR env (override — debugging / test injection)
    2. <ws>/omni_kit/config/network/, derived from realpath(__file__)
    """
    env_dir = os.environ.get("VOICE_ROBOT_CONFIG_DIR", "").strip()
    if env_dir:
        return env_dir, "VOICE_ROBOT_CONFIG_DIR env"
    # realpath resolves the install/share/...launch.py symlink back to the
    # source: <ws>/omni_kit/src/apps/ur5_voice_app/launch/phase1_mvp.launch.py
    launch_src = os.path.realpath(__file__)
    pkg_src = os.path.dirname(os.path.dirname(launch_src))
    omni_kit_dir = os.path.abspath(os.path.join(pkg_src, "..", "..", ".."))
    return os.path.join(omni_kit_dir, "config", "network"), "source tree (symlink-install)"


def _select_yaml(context, config_dir):
    """4-tier yaml selection. Returns (yaml_path, source_label, [warnings])."""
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


def generate_launch_description():
    robot_ip = LaunchConfiguration("robot_ip")
    compute_box_ip = LaunchConfiguration("compute_box_ip")
    gripper_type = LaunchConfiguration("gripper_type")
    command_source = LaunchConfiguration("command_source")
    mock_driver = LaunchConfiguration("mock_driver")
    voice_stack_delay = LaunchConfiguration("voice_stack_delay")
    pendant_warn_timeout = LaunchConfiguration("pendant_warn_timeout")

    declare_args = [
        DeclareLaunchArgument(
            "config_profile", default_value="",
            description=(
                "Network yaml profile name (filename without .yaml). "
                "Empty = auto-detect (VOICE_ROBOT_PROFILE env → PC IP "
                "192.168.1.0/24 match → sample.yaml fallback)."
            ),
        ),
        DeclareLaunchArgument(
            "robot_ip", default_value="",
            description=(
                "UR5 IP address. Empty (default) = loaded from network yaml. "
                "Non-empty value overrides yaml for one-shot debugging."
            ),
        ),
        DeclareLaunchArgument(
            "compute_box_ip", default_value="",
            description=(
                "OnRobot Compute Box IP (Modbus TCP). Empty = loaded from "
                "yaml. Non-empty overrides yaml. Distinct from robot_ip — "
                "without this the onrobot include would inherit robot_ip "
                "from the parent's LaunchConfiguration namespace and "
                "Modbus-connect to the wrong host (Session 8a integration trap)."
            ),
        ),
        DeclareLaunchArgument(
            "gripper_type", default_value="2fg7",
            description="OnRobot gripper model passed to onrobot_driver",
        ),
        DeclareLaunchArgument(
            "command_source", default_value="topic",
            description=(
                "slot_runner CommandSource — 'topic' for STT integration "
                "(/ur5_command), 'keyboard' for raw key input"
            ),
        ),
        DeclareLaunchArgument(
            "mock_driver", default_value="false",
            description=(
                "LLM_AGENT_MOCK_DRIVER env — 'true' uses MockToolClient "
                "(console output, no /ur5_command publish); 'false' uses "
                "RealToolClient with real /ur5_command + /tts/text wiring"
            ),
        ),
        DeclareLaunchArgument(
            "voice_stack_delay", default_value="8.0",
            description=(
                "Extra delay (s) after the joint_state_sentinel exits before "
                "voice_stack starts. Covers slot_runner Pick Ready transit time."
            ),
        ),
        DeclareLaunchArgument(
            "pendant_warn_timeout", default_value="20.0",
            description=(
                "Seconds to wait for /io_and_status_controller/robot_program_running "
                "to publish data=True (pendant ▶ Play) before warning the user. "
                "Sentinel never fails — keeps waiting."
            ),
        ),
    ]

    network_config = OpaqueFunction(function=_load_network_config)

    # --- 1. UR Driver (blocks internally on reverse interface until ▶) ---
    ur_control = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare("ur_robot_driver"), "launch", "ur_control.launch.py",
            ]),
        ]),
        launch_arguments={
            "ur_type": "ur5",
            "robot_ip": robot_ip,
            "launch_rviz": "true",
            "initial_joint_controller": "passthrough_trajectory_controller",
        }.items(),
    )

    # --- 2. OnRobot gripper (+2s stagger so logs are readable) ---
    # compute_box_ip is passed *explicitly* — without this the onrobot
    # include inherits the parent's UR5 robot_ip via LaunchConfiguration
    # namespace and Modbus-connects to the wrong host (Session 8a trap).
    onrobot = TimerAction(
        period=2.0,
        actions=[IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("onrobot_driver"), "launch", "onrobot.launch.py",
                ]),
            ]),
            launch_arguments={
                "robot_ip": compute_box_ip,
                "gripper_type": gripper_type,
            }.items(),
        )],
    )

    # --- 3. MoveIt2 (+2s stagger, parallel with OnRobot) ---
    moveit = TimerAction(
        period=2.0,
        actions=[IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("ur_moveit_config"), "launch", "ur_moveit.launch.py",
                ]),
            ]),
            launch_arguments={
                "ur_type": "ur5",
            }.items(),
        )],
    )

    # --- 4. slot_runner (+6s stagger — MoveIt2 services warmup) ---
    # ur5_waypoint_controller/slot_runner uses MoveIt's FollowJointTrajectory
    # action server, not direct rtde — so robot_ip is NOT a parameter here.
    slot_runner = TimerAction(
        period=6.0,
        actions=[IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("ur5_waypoint_controller"),
                    "launch", "slot_runner.launch.py",
                ]),
            ]),
            launch_arguments={
                "command_source": command_source,
            }.items(),
        )],
    )

    # --- 5. joint_state_sentinel (waits for ▶ Play, exits on first /joint_states) ---
    sentinel = Node(
        package="ur5_voice_app",
        executable="joint_state_sentinel",
        name="joint_state_sentinel",
        output="screen",
        parameters=[{"warn_timeout_s": pendant_warn_timeout}],
    )

    # --- 6. voice_stack — fired by OnProcessExit(sentinel) + voice_stack_delay ---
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
        ur_control,
        onrobot,
        moveit,
        slot_runner,
        sentinel,
        voice_stack_after_sentinel,
    ])
