"""ext_control_node — UR5 External Control + MoveIt2 Pilz Action server.

`/ur5/move_to_pose` (voice_robot_interfaces.action.MoveToPose) 액션을 노출.
goal을 받아 reference_frame ("base" | "tool" | "home")에 따라 target 계산 후
PilzClient를 통해 PTP/LIN 모션을 수행한다.

추가 인터페이스 (Phase 2):
  /ur5/ext/emergency_stop  voice_robot_interfaces/EmergencyStop  음성/외부 정지
  /ur5/ext/recover         std_srvs/Trigger                       protective stop 복구
  /ur5/motion_state        std_msgs/String                        모션 상태 publish

스레드 모델:
  - MultiThreadedExecutor (4 threads)
  - ActionServer execute_callback: MutuallyExclusiveCallbackGroup (모션 직렬화)
  - estop / recover / safety_mode: ReentrantCallbackGroup (모션 중에도 콜백)
  - PilzClient의 ActionClient: 자체 ReentrantCallbackGroup
"""

import math
import time
from dataclasses import replace
from datetime import datetime, timezone
from typing import Optional

import rclpy
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import (
    MutuallyExclusiveCallbackGroup,
    ReentrantCallbackGroup,
)
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import (
    HistoryPolicy,
    QoSDurabilityPolicy,
    QoSProfile,
    QoSReliabilityPolicy,
)

from controller_manager_msgs.srv import ListControllers, SwitchController
from geometry_msgs.msg import Pose, PoseStamped, Vector3
from moveit_msgs.srv import GetPositionFK
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, String
from std_srvs.srv import Trigger
from ur_dashboard_msgs.msg import SafetyMode
from ur_dashboard_msgs.srv import GetProgramState, GetRobotMode, GetSafetyMode
from voice_robot_interfaces.action import MoveToPose
from voice_robot_interfaces.msg import VisionPickPoseArray
from voice_robot_interfaces.srv import (
    EmergencyStop,
    ListPrograms,
    ListWaypoints,
    MoveToWaypoint,
    RunProgram,
    SaveProgram,
    SaveWaypoint,
    SaveWaypointFromJoints,
    SetFreedrive,
    SetGripper,
)

from .frame_resolver import FrameResolver
from .freedrive_manager import FreedriveManager
from .pilz_client import PilzClient
from .program_runner import (
    ProgramRunner,
    ProgramStorage,
    YamlProgramBackend,
    build_pickplace_program,
)
from .safety import WorkspaceBox, check_target_in_workspace, check_trajectory_joint_delta
from .units import deg_to_rad
from .vision_waypoint import (
    build_vision_approach_pose,
    selected_vision_pick_pose_from_candidates,
)
from .waypoint_sources import (
    parse_save_waypoint_source,
    pose_stamped_from_vision_detection_center,
)
from .waypoint_storage import WaypointData, WaypointStorage, YamlBackend, validate_name


VALID_FRAMES = ("base", "tool", "home")
VALID_MOTIONS = ("PTP", "LIN")

# ur_dashboard_msgs/msg/RobotMode 상수 (값 → 이름)
_ROBOT_MODE_NAMES = {
    -1: "NO_CONTROLLER", 0: "DISCONNECTED", 1: "CONFIRM_SAFETY", 2: "BOOTING",
    3: "POWER_OFF", 4: "POWER_ON", 5: "IDLE", 6: "BACKDRIVE",
    7: "RUNNING", 8: "UPDATING_FIRMWARE",
}

# ur_dashboard_msgs/msg/SafetyMode 상수 (값 → 이름)
_SAFETY_MODE_NAMES = {
    1: "NORMAL", 2: "REDUCED", 3: "PROTECTIVE_STOP", 4: "RECOVERY",
    5: "SAFEGUARD_STOP", 6: "SYSTEM_EMERGENCY_STOP", 7: "ROBOT_EMERGENCY_STOP",
    8: "VIOLATION", 9: "FAULT", 10: "VALIDATE_JOINT_ID", 11: "UNDEFINED",
    12: "AUTOMATIC_MODE_SAFEGUARD_STOP", 13: "SYSTEM_THREE_POSITION_ENABLING_STOP",
}


class ExtControlNode(Node):
    def __init__(self) -> None:
        super().__init__("ext_control_node")

        # ── Parameters ─────────────────────────────────────────────────
        self.declare_parameter("move_group_name", "ur_manipulator")
        self.declare_parameter("base_frame", "base_link")
        self.declare_parameter("planning_link", "tool0")
        self.declare_parameter("tcp_frame", "tool0_controller")
        self.declare_parameter("default_vel_scale", 0.1)
        self.declare_parameter("default_acc_scale", 0.1)
        self.declare_parameter("max_joint_delta_rad", 3.14159)
        self.declare_parameter("workspace_x_min", -0.7)
        self.declare_parameter("workspace_x_max", 0.7)
        self.declare_parameter("workspace_y_min", -0.7)
        self.declare_parameter("workspace_y_max", 0.7)
        self.declare_parameter("workspace_z_min", 0.0)
        self.declare_parameter("workspace_z_max", 1.2)
        self.declare_parameter("pilz_pipeline_id", "pilz")
        self.declare_parameter("position_tolerance_m", 0.001)
        self.declare_parameter("orientation_tolerance_rad", 0.0175)
        # tool0 → TCP offset (mm, tool0 frame 기준 vector). 펜던트 TCP 설정과 일치해야
        # ROS 명령 좌표가 폴리스코프 표시 TCP 좌표와 동기화됨.
        self.declare_parameter("tcp_offset_xyz_mm", [0.0, 0.0, 0.0])
        self.declare_parameter(
            "home_joints_deg", [0.0, -90.0, 90.0, -90.0, -90.0, 0.0]
        )
        self.declare_parameter("safety_mode_topic", "/io_and_status_controller/safety_mode")
        self.declare_parameter("dashboard_stop_service", "/dashboard_client/stop")
        self.declare_parameter("dashboard_play_service", "/dashboard_client/play")
        self.declare_parameter(
            "dashboard_unlock_service", "/dashboard_client/unlock_protective_stop"
        )
        # urscript_interface 토픽 — robot에 URScript 직접 push (즉시 정지에 사용)
        self.declare_parameter(
            "urscript_command_topic", "/urscript_interface/script_command"
        )
        # 정지 deceleration (rad/s^2). graceful=true / false 분기.
        self.declare_parameter("stop_decel_graceful", 2.0)
        self.declare_parameter("stop_decel_hard", 8.0)
        # recover 후 controller_stopper의 자동 활성화 처리 시간 대기. 0이면 wait 없음.
        self.declare_parameter("recover_post_wait_sec", 0.0)
        # Step A — recover 진단용 service 경로 + 타임아웃.
        self.declare_parameter(
            "dashboard_get_robot_mode_service", "/dashboard_client/get_robot_mode"
        )
        self.declare_parameter(
            "dashboard_get_program_state_service", "/dashboard_client/get_program_state"
        )
        self.declare_parameter(
            "dashboard_get_safety_mode_service", "/dashboard_client/get_safety_mode"
        )
        self.declare_parameter(
            "controller_manager_list_service", "/controller_manager/list_controllers"
        )
        self.declare_parameter(
            "controller_manager_switch_service", "/controller_manager/switch_controller"
        )
        self.declare_parameter("motion_controller_name", "scaled_joint_trajectory_controller")
        self.declare_parameter("diagnostic_call_timeout_sec", 1.0)
        # Step B — robot_program_running topic 기반 결정적 wait
        self.declare_parameter(
            "robot_program_running_topic",
            "/io_and_status_controller/robot_program_running",
        )
        self.declare_parameter("recover_program_running_timeout_sec", 5.0)
        self.declare_parameter("recover_force_stop_before_play", False)
        self.declare_parameter("recover_force_stop_settle_sec", 0.3)
        self.declare_parameter("recover_use_explicit_switch_controller", False)
        self.declare_parameter("recover_explicit_switch_delay_sec", 0.5)

        # Freedrive (Phase 4 Step 1) — controller switch + 주기 publish 토글.
        self.declare_parameter(
            "freedrive_enable_topic",
            "/freedrive_mode_controller/enable_freedrive_mode",
        )
        self.declare_parameter("freedrive_controller_name", "freedrive_mode_controller")
        self.declare_parameter("freedrive_enable_publish_rate_hz", 5.0)
        self.declare_parameter("freedrive_switch_settle_sec", 0.3)
        self.declare_parameter("freedrive_motion_active_timeout_sec", 2.0)

        # TCP pose 캐싱 — waypoint capture(Step 2)에서 latest pose 사용.
        self.declare_parameter("tcp_pose_topic", "/tcp_pose_broadcaster/pose")
        # joint_states 캐싱 — waypoint capture 시 joints 같이 yaml 저장 (IK 우회).
        self.declare_parameter("joint_states_topic", "/joint_states")
        # Vision pick pose 캐싱 — 예약 waypoint/source override에서 latest pose 사용.
        self.declare_parameter("vision_pick_pose_topic", "/vision/pick_pose")
        self.declare_parameter("vision_pick_poses_topic", "/vision/pick_poses")
        self.declare_parameter("vision_virtual_waypoint_name", "vision")
        self.declare_parameter("vision_approach_offset_z_mm", 100.0)
        self.declare_parameter("vision_pose_max_age_sec", 5.0)

        # Waypoint storage (Phase 4 Step 2). 디렉토리 미존재 시 자동 생성.
        # 권한 없으면 노드 init에서 PermissionError 발생 → 노드 시작 차단.
        self.declare_parameter(
            "waypoints_dir",
            "/workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/waypoints",
        )

        # Program storage (Phase 4 Step 3). waypoint sequence + action을 묶은 프로그램.
        self.declare_parameter(
            "programs_dir",
            "/workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/programs",
        )

        # Gripper service (Phase 4 v2 — partial wire). ProgramRunner action step이 호출.
        # 미존재/미실행 시 soft fallback (warning + 0.5s sleep). OnRobot 등 외부
        # driver가 SetGripper.srv 노출하면 자동 wire.
        self.declare_parameter("gripper_service_path", "/ur5/set_gripper")
        self.declare_parameter("gripper_call_timeout_sec", 8.0)

        p = self.get_parameter
        self._move_group_name = p("move_group_name").value
        self._base_frame = p("base_frame").value
        self._planning_link = p("planning_link").value
        self._tcp_frame = p("tcp_frame").value
        self._default_vel = p("default_vel_scale").value
        self._default_acc = p("default_acc_scale").value
        self._pilz_pipeline = p("pilz_pipeline_id").value
        self._pos_tol = p("position_tolerance_m").value
        self._ori_tol = p("orientation_tolerance_rad").value
        tcp_off_mm = list(p("tcp_offset_xyz_mm").value)
        if len(tcp_off_mm) != 3:
            self.get_logger().warn(
                f"tcp_offset_xyz_mm은 3-vector여야 함 (got {tcp_off_mm}). [0,0,0]으로 fallback."
            )
            tcp_off_mm = [0.0, 0.0, 0.0]
        self._tcp_offset_xyz_m = tuple(float(v) / 1000.0 for v in tcp_off_mm)
        self._max_joint_delta = p("max_joint_delta_rad").value
        self._home_joints_deg = list(p("home_joints_deg").value)
        self._safety_mode_topic = p("safety_mode_topic").value
        self._dashboard_stop_path = p("dashboard_stop_service").value
        self._dashboard_play_path = p("dashboard_play_service").value
        self._dashboard_unlock_path = p("dashboard_unlock_service").value
        self._urscript_topic = p("urscript_command_topic").value
        self._stop_decel_graceful = float(p("stop_decel_graceful").value)
        self._stop_decel_hard = float(p("stop_decel_hard").value)
        self._recover_post_wait = float(p("recover_post_wait_sec").value)
        self._dash_get_robot_mode_path = p("dashboard_get_robot_mode_service").value
        self._dash_get_program_state_path = p("dashboard_get_program_state_service").value
        self._dash_get_safety_mode_path = p("dashboard_get_safety_mode_service").value
        self._cm_list_path = p("controller_manager_list_service").value
        self._cm_switch_path = p("controller_manager_switch_service").value
        self._motion_controller_name = p("motion_controller_name").value
        self._diag_timeout = float(p("diagnostic_call_timeout_sec").value)
        self._rpr_topic = p("robot_program_running_topic").value
        self._recover_rpr_timeout = float(p("recover_program_running_timeout_sec").value)
        self._recover_force_stop = bool(p("recover_force_stop_before_play").value)
        self._recover_force_stop_settle = float(p("recover_force_stop_settle_sec").value)
        self._recover_use_switch = bool(p("recover_use_explicit_switch_controller").value)
        self._recover_switch_delay = float(p("recover_explicit_switch_delay_sec").value)
        self._freedrive_enable_topic = p("freedrive_enable_topic").value
        self._freedrive_ctrl_name = p("freedrive_controller_name").value
        self._freedrive_pub_rate = float(p("freedrive_enable_publish_rate_hz").value)
        self._freedrive_settle = float(p("freedrive_switch_settle_sec").value)
        self._freedrive_motion_timeout = float(p("freedrive_motion_active_timeout_sec").value)
        self._tcp_pose_topic = p("tcp_pose_topic").value
        self._joint_states_topic = p("joint_states_topic").value
        self._vision_pick_pose_topic = p("vision_pick_pose_topic").value
        self._vision_pick_poses_topic = p("vision_pick_poses_topic").value
        self._vision_virtual_waypoint_name = str(
            p("vision_virtual_waypoint_name").value
        ).strip()
        if not self._vision_virtual_waypoint_name:
            self.get_logger().warn(
                "vision_virtual_waypoint_name이 비어있어 'vision'으로 fallback."
            )
            self._vision_virtual_waypoint_name = "vision"
        self._vision_approach_offset_z_mm = float(
            p("vision_approach_offset_z_mm").value
        )
        self._vision_pose_max_age_sec = float(p("vision_pose_max_age_sec").value)
        self._waypoints_dir = p("waypoints_dir").value
        self._programs_dir = p("programs_dir").value
        self._gripper_service_path = p("gripper_service_path").value
        self._gripper_call_timeout = float(p("gripper_call_timeout_sec").value)
        self._workspace = WorkspaceBox(
            x_min=p("workspace_x_min").value, x_max=p("workspace_x_max").value,
            y_min=p("workspace_y_min").value, y_max=p("workspace_y_max").value,
            z_min=p("workspace_z_min").value, z_max=p("workspace_z_max").value,
        )

        # 향후 named home pose 확장: yaml에 home_pick, home_place 등 추가 가능.
        self._home_poses = {"": self._home_joints_deg, "default": self._home_joints_deg}

        # ── Helpers ────────────────────────────────────────────────────
        self._resolver = FrameResolver(
            self, base_frame=self._base_frame, tcp_frame=self._tcp_frame,
            tcp_offset_xyz_m=self._tcp_offset_xyz_m,
        )
        self._pilz = PilzClient(
            self,
            move_group_name=self._move_group_name,
            planning_link=self._planning_link,
            base_frame=self._base_frame,
            pilz_pipeline_id=self._pilz_pipeline,
            position_tolerance_m=self._pos_tol,
            orientation_tolerance_rad=self._ori_tol,
        )

        # ── Callback groups ────────────────────────────────────────────
        self._motion_cbg = MutuallyExclusiveCallbackGroup()  # 모션 직렬화
        self._cancel_cbg = ReentrantCallbackGroup()          # estop / safety / recover

        # ── Action server ──────────────────────────────────────────────
        self._action_server = ActionServer(
            self, MoveToPose, "/ur5/move_to_pose",
            execute_callback=self._execute_callback,
            goal_callback=self._goal_callback,
            cancel_callback=self._cancel_callback,
            callback_group=self._motion_cbg,
        )

        # ── Emergency stop service ─────────────────────────────────────
        self._srv_estop = self.create_service(
            EmergencyStop, "/ur5/ext/emergency_stop",
            self._on_emergency_stop,
            callback_group=self._cancel_cbg,
        )

        # ── Recover service ────────────────────────────────────────────
        self._srv_recover = self.create_service(
            Trigger, "/ur5/ext/recover",
            self._on_recover,
            callback_group=self._cancel_cbg,
        )

        # ── Dashboard service clients (stop / play / unlock protective) ──
        self._dashboard_stop_cli = self.create_client(
            Trigger, self._dashboard_stop_path, callback_group=self._cancel_cbg,
        )
        self._dashboard_play_cli = self.create_client(
            Trigger, self._dashboard_play_path, callback_group=self._cancel_cbg,
        )
        self._dashboard_unlock_cli = self.create_client(
            Trigger, self._dashboard_unlock_path, callback_group=self._cancel_cbg,
        )

        # ── Diagnostic clients (Phase 3 Step A) ──
        # recover 단계별 robot 상태 조회용. 모두 _cancel_cbg(Reentrant)에 묶어 motion 중에도
        # callback 가능. 조회 실패는 진단 라벨 'TIMEOUT'/'UNAVAIL'로만 표기 (recover 흐름은
        # 막지 않음).
        self._dash_get_robot_mode_cli = self.create_client(
            GetRobotMode, self._dash_get_robot_mode_path, callback_group=self._cancel_cbg,
        )
        self._dash_get_program_state_cli = self.create_client(
            GetProgramState, self._dash_get_program_state_path, callback_group=self._cancel_cbg,
        )
        self._dash_get_safety_mode_cli = self.create_client(
            GetSafetyMode, self._dash_get_safety_mode_path, callback_group=self._cancel_cbg,
        )
        self._cm_list_cli = self.create_client(
            ListControllers, self._cm_list_path, callback_group=self._cancel_cbg,
        )
        # Step B fallback — controller_stopper 자동 활성이 실패할 때만 BEST_EFFORT activate.
        # default 비활성화. STRICT race 방지 위해 호출 전 settle.
        self._cm_switch_cli = self.create_client(
            SwitchController, self._cm_switch_path, callback_group=self._cancel_cbg,
        )

        # ── robot_program_running subscriber (Phase 3 Step B) ──
        # publisher(gpio_controller)는 latched QoS (TRANSIENT_LOCAL + RELIABLE)로 publish.
        # sub QoS도 일치시켜야 첫 latched 값을 즉시 수신.
        self._rpr_value: Optional[bool] = None
        self._rpr_last_change_t: Optional[float] = None
        qos_latched = QoSProfile(
            depth=1,
            reliability=QoSReliabilityPolicy.RELIABLE,
            durability=QoSDurabilityPolicy.TRANSIENT_LOCAL,
            history=HistoryPolicy.KEEP_LAST,
        )
        self._rpr_sub = self.create_subscription(
            Bool, self._rpr_topic, self._on_robot_program_running,
            qos_latched, callback_group=self._cancel_cbg,
        )

        # ── URScript publisher (즉시 정지용) ───────────────────────────
        # ur_robot_driver의 urscript_interface 노드가 토픽 받아서 robot에 push.
        # secondary interface 통해 robot 측에 ~ms 단위로 도달. 가장 빠른 정지 채널.
        self._urscript_pub = self.create_publisher(String, self._urscript_topic, 10)

        # ── SafetyMode subscriber (protective stop 자동 감지) ──────────
        self._last_safety = SafetyMode.NORMAL
        self._safety_sub = self.create_subscription(
            SafetyMode, self._safety_mode_topic,
            self._on_safety_mode, 10,
            callback_group=self._cancel_cbg,
        )

        # ── TCP pose subscriber (waypoint capture용 latest pose 캐시) ─
        # PoseBroadcaster는 controller_manager update rate(보통 500Hz)로 publish.
        # 우리는 'latest 1개만 캐싱'이 목적이라 BEST_EFFORT + depth=1로 부하 최소화.
        # default(RELIABLE + depth=10)로 두면 DDS layer에 backlog 쌓여 같은 RMW 위 다른
        # 노드(ur_ros2_control_node) RTDE pipeline까지 overflow 시킬 수 있음 (실측 확인).
        self._latest_tcp_pose: Optional[PoseStamped] = None
        tcp_pose_qos = QoSProfile(
            depth=1,
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            durability=QoSDurabilityPolicy.VOLATILE,
            history=HistoryPolicy.KEEP_LAST,
        )
        self._tcp_pose_sub = self.create_subscription(
            PoseStamped, self._tcp_pose_topic,
            self._on_tcp_pose, tcp_pose_qos,
            callback_group=self._cancel_cbg,
        )

        # ── Vision pick pose subscriber (예약 waypoint/source override용) ─
        # 최신 1개만 사용한다. BEST_EFFORT 요청은 object_detector의 RELIABLE
        # publish와도 호환되고, 센서 계열 BEST_EFFORT publisher에도 붙을 수 있다.
        self._latest_vision_pick_pose: Optional[PoseStamped] = None
        self._latest_vision_pick_pose_at: Optional[float] = None
        self._latest_vision_pick_poses: Optional[VisionPickPoseArray] = None
        self._latest_vision_pick_poses_at: Optional[float] = None
        self._vision_pick_pose_sub = self.create_subscription(
            PoseStamped, self._vision_pick_pose_topic,
            self._on_vision_pick_pose, tcp_pose_qos,
            callback_group=self._cancel_cbg,
        )
        self._vision_pick_poses_sub = self.create_subscription(
            VisionPickPoseArray, self._vision_pick_poses_topic,
            self._on_vision_pick_poses, tcp_pose_qos,
            callback_group=self._cancel_cbg,
        )

        # ── joint_states subscriber (latest joints 캐싱 — waypoint joint config 저장) ─
        # /joint_states publisher (joint_state_broadcaster)도 BEST_EFFORT가 일반.
        # latest 1개 캐싱 목적이라 동일 QoS.
        self._latest_joint_state: Optional[JointState] = None
        self._joint_states_sub = self.create_subscription(
            JointState, self._joint_states_topic,
            self._on_joint_state, tcp_pose_qos,
            callback_group=self._cancel_cbg,
        )

        # ── Freedrive manager + service ────────────────────────────────
        self._freedrive_mgr = FreedriveManager(
            node=self,
            switch_client=self._cm_switch_cli,
            enable_topic=self._freedrive_enable_topic,
            freedrive_controller_name=self._freedrive_ctrl_name,
            motion_controller_name=self._motion_controller_name,
            publish_rate_hz=self._freedrive_pub_rate,
            switch_settle_sec=self._freedrive_settle,
            motion_active_timeout_sec=self._freedrive_motion_timeout,
            controller_state_fetch=self._fetch_motion_controller_state,
            service_call=self._call_service_polled,
        )
        self._srv_freedrive = self.create_service(
            SetFreedrive, "/ur5/ext/set_freedrive",
            self._on_set_freedrive,
            callback_group=self._cancel_cbg,
        )

        # ── Waypoint storage + services ────────────────────────────────
        # YamlBackend 생성 시 write 권한 검증. 권한 없으면 PermissionError로 노드 차단.
        self._waypoint_storage = WaypointStorage(YamlBackend(self._waypoints_dir))
        self._tcp_offset_xyz_mm = list(tcp_off_mm)  # 저장용 mm 보존 (이미 위에서 m로 변환했지만)
        self._srv_save_wp = self.create_service(
            SaveWaypoint, "/ur5/ext/save_waypoint",
            self._on_save_waypoint,
            callback_group=self._cancel_cbg,
        )
        self._srv_list_wp = self.create_service(
            ListWaypoints, "/ur5/ext/list_waypoints",
            self._on_list_waypoints,
            callback_group=self._cancel_cbg,
        )
        # move_to_waypoint는 motion 직렬화 위해 motion_cbg(MutuallyExclusive)로.
        self._srv_move_wp = self.create_service(
            MoveToWaypoint, "/ur5/ext/move_to_waypoint",
            self._on_move_to_waypoint,
            callback_group=self._motion_cbg,
        )

        # save_waypoint_from_joints — joint 6개로 가상 FK 후 yaml 저장. robot 안 움직임.
        # MoveIt move_group의 default capability /compute_fk 호출. unavailable 시 reject.
        self._compute_fk_cli = self.create_client(
            GetPositionFK, "/compute_fk",
            callback_group=self._cancel_cbg,
        )
        self._srv_save_wp_from_joints = self.create_service(
            SaveWaypointFromJoints, "/ur5/ext/save_waypoint_from_joints",
            self._on_save_waypoint_from_joints,
            callback_group=self._cancel_cbg,
        )

        # ── SetGripper client (action step v2 partial wire) ────────────
        # 노드 init 시점에 service 미존재해도 client는 만들 수 있음 (lazy discovery).
        # 호출 시점에 service_is_ready()로 검증 + unavailable이면 ProgramRunner가 fallback.
        self._gripper_cli = self.create_client(
            SetGripper, self._gripper_service_path, callback_group=self._cancel_cbg,
        )

        # ── Program storage + runner + service ─────────────────────────
        self._program_storage = ProgramStorage(YamlProgramBackend(self._programs_dir))
        self._program_runner = ProgramRunner(
            node=self,
            pilz_client=self._pilz,
            frame_resolver=self._resolver,
            waypoint_storage=self._waypoint_storage,
            program_storage=self._program_storage,
            default_vel_scale=self._default_vel,
            default_acc_scale=self._default_acc,
            workspace_check_fn=lambda pose: check_target_in_workspace(pose, self._workspace),
            gripper_client=self._gripper_cli,
            gripper_request_factory=SetGripper.Request,
            gripper_call_timeout_sec=self._gripper_call_timeout,
        )
        # run_program은 long-running motion이라 motion_cbg(MutuallyExclusive)로.
        self._srv_run_program = self.create_service(
            RunProgram, "/ur5/ext/run_program",
            self._on_run_program,
            callback_group=self._motion_cbg,
        )
        # save / list는 motion 무관 — cancel_cbg.
        self._srv_save_program = self.create_service(
            SaveProgram, "/ur5/ext/save_program",
            self._on_save_program,
            callback_group=self._cancel_cbg,
        )
        self._srv_list_programs = self.create_service(
            ListPrograms, "/ur5/ext/list_programs",
            self._on_list_programs,
            callback_group=self._cancel_cbg,
        )

        # ── Motion state publisher ─────────────────────────────────────
        self._motion_state = "idle"
        self._state_pub = self.create_publisher(String, "/ur5/motion_state", 10)
        self._set_state("idle")  # 첫 publish

        self.get_logger().info(
            f"ext_control_node started. "
            f"base_frame={self._base_frame} planning_link={self._planning_link} "
            f"tcp_frame={self._tcp_frame} pipeline={self._pilz_pipeline}"
        )
        self.get_logger().info(
            f"home_joints_deg={self._home_joints_deg} "
            f"safety_mode_topic={self._safety_mode_topic}"
        )
        tcp_mm = tuple(v * 1000.0 for v in self._tcp_offset_xyz_m)
        self.get_logger().info(
            f"tcp_offset_xyz_mm={tcp_mm} (tool0 → TCP, base 분기 입력은 TCP target으로 해석)"
        )
        self.get_logger().info(
            f"vision virtual waypoint={self._vision_virtual_waypoint_name!r} "
            f"topic={self._vision_pick_pose_topic} candidates={self._vision_pick_poses_topic} "
            f"approach_offset_z_mm={self._vision_approach_offset_z_mm} "
            f"max_age_sec={self._vision_pose_max_age_sec}"
        )

    # ── Action: Goal/Cancel callbacks ──────────────────────────────────

    def _goal_callback(self, goal_request) -> GoalResponse:
        # joint mode (cmd/move_joint path) — joint_angles_deg가 채워지면 우선 분기.
        joint_len = len(goal_request.joint_angles_deg)
        if joint_len == 6:
            self.get_logger().info(
                f"Goal: JOINT mode dry_run={goal_request.dry_run} "
                f"joint_angles_deg={list(goal_request.joint_angles_deg)}"
            )
            return GoalResponse.ACCEPT
        if joint_len != 0:
            self.get_logger().error(
                f"joint_angles_deg length must be 0 (pose mode) or 6 (joint mode), got {joint_len}"
            )
            return GoalResponse.REJECT

        # pose mode (기존)
        self.get_logger().info(
            f"Goal: frame={goal_request.reference_frame!r} "
            f"motion={goal_request.motion_type!r} dry_run={goal_request.dry_run} "
            f"home_name={goal_request.home_name!r}"
        )
        if goal_request.reference_frame not in VALID_FRAMES:
            self.get_logger().error(
                f"reference_frame must be one of {VALID_FRAMES}, "
                f"got {goal_request.reference_frame!r}"
            )
            return GoalResponse.REJECT
        # home은 motion_type 무시 (항상 PTP). base/tool은 motion_type 필수.
        if goal_request.reference_frame != "home":
            if goal_request.motion_type not in VALID_MOTIONS:
                self.get_logger().error(
                    f"motion_type must be one of {VALID_MOTIONS}, "
                    f"got {goal_request.motion_type!r}"
                )
                return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    def _cancel_callback(self, goal_handle) -> CancelResponse:
        self.get_logger().warn("Cancel requested → MoveGroup goal 정리")
        self._set_state("cancelling")
        self._pilz.cancel_current()
        return CancelResponse.ACCEPT

    # ── Action: Execute ────────────────────────────────────────────────

    def _execute_callback(self, goal_handle):
        goal = goal_handle.request

        # joint mode (cmd/move_joint path) — joint_angles_deg가 채워지면 reference_frame 무시
        if len(goal.joint_angles_deg) == 6:
            return self._execute_joint(goal_handle)
        if goal.reference_frame == "home":
            return self._execute_home(goal_handle)
        return self._execute_pose(goal_handle)

    def _execute_pose(self, goal_handle):
        """base 절대 / tool 상대 pose goal 처리."""
        goal = goal_handle.request
        result = MoveToPose.Result()

        self._set_state("planning")
        fb = MoveToPose.Feedback()
        fb.phase = "planning"
        fb.progress = 0.0
        goal_handle.publish_feedback(fb)

        # 1) frame resolve
        target_pose, msg = self._resolver.resolve(
            goal.reference_frame, goal.position_mm, goal.orientation_rpy_deg
        )
        if target_pose is None:
            self._set_state("idle")
            result.success = False
            result.message = f"frame resolve 실패: {msg}"
            goal_handle.abort()
            return result

        # 2) workspace pre-check
        ok, msg = check_target_in_workspace(target_pose, self._workspace)
        if not ok:
            self.get_logger().error(f"safety: {msg}")
            self._set_state("idle")
            result.success = False
            result.message = f"safety: {msg}"
            goal_handle.abort()
            return result

        # 3) MoveGroup 서버 대기
        if not self._pilz.wait_for_server(timeout_sec=5.0):
            self._set_state("idle")
            result.success = False
            result.message = "/move_action server unavailable"
            goal_handle.abort()
            return result

        # 4) vel/acc 기본값 적용
        vel = goal.vel_scale if goal.vel_scale > 0.0 else self._default_vel
        acc = goal.acc_scale if goal.acc_scale > 0.0 else self._default_acc

        # 5) 실행
        if not goal.dry_run:
            self._set_state("executing")
        fb.phase = "executing" if not goal.dry_run else "planning"
        goal_handle.publish_feedback(fb)

        pilz_result = self._pilz.plan_and_execute(
            target_pose=target_pose, motion_type=goal.motion_type,
            vel_scale=vel, acc_scale=acc, dry_run=goal.dry_run,
        )

        # 5.5) joint delta sanity (dry_run 한정)
        if pilz_result.success and goal.dry_run and pilz_result.trajectory is not None:
            ok, msg = check_trajectory_joint_delta(
                pilz_result.trajectory, self._max_joint_delta
            )
            if not ok:
                self.get_logger().error(f"safety: {msg}")
                pilz_result.success = False
                pilz_result.message = f"safety: {msg}"

        return self._finalize_result(goal_handle, pilz_result, fb)

    def _execute_home(self, goal_handle):
        """home joint config로 PTP."""
        goal = goal_handle.request
        result = MoveToPose.Result()

        self._set_state("planning")
        fb = MoveToPose.Feedback()
        fb.phase = "planning"
        fb.progress = 0.0
        goal_handle.publish_feedback(fb)

        home_deg = self._home_poses.get(goal.home_name)
        if home_deg is None:
            self._set_state("idle")
            result.success = False
            result.message = (
                f"unknown home_name: {goal.home_name!r}. "
                f"available: {sorted(k for k in self._home_poses if k)}"
            )
            goal_handle.abort()
            return result

        if not self._pilz.wait_for_server(timeout_sec=5.0):
            self._set_state("idle")
            result.success = False
            result.message = "/move_action server unavailable"
            goal_handle.abort()
            return result

        vel = goal.vel_scale if goal.vel_scale > 0.0 else self._default_vel
        acc = goal.acc_scale if goal.acc_scale > 0.0 else self._default_acc
        home_rad = [math.radians(d) for d in home_deg]

        if not goal.dry_run:
            self._set_state("executing")
        fb.phase = "executing" if not goal.dry_run else "planning"
        goal_handle.publish_feedback(fb)

        pilz_result = self._pilz.plan_and_execute_joint(
            target_joints=home_rad, vel_scale=vel, acc_scale=acc, dry_run=goal.dry_run,
        )

        return self._finalize_result(goal_handle, pilz_result, fb)

    def _execute_joint(self, goal_handle):
        """cmd/move_joint path — joint_angles_deg 직접 지정.

        IK 우회. 자세 의도 명시 가능 (ISSUE-2 단기 우회). frame 정합도 무관 (ISSUE-3).
        """
        goal = goal_handle.request
        result = MoveToPose.Result()

        self._set_state("planning")
        fb = MoveToPose.Feedback()
        fb.phase = "planning"
        fb.progress = 0.0
        goal_handle.publish_feedback(fb)

        target_joints_deg = list(goal.joint_angles_deg)
        if len(target_joints_deg) != 6:
            self._set_state("idle")
            result.success = False
            result.message = (
                f"joint_angles_deg length must be 6, got {len(target_joints_deg)}"
            )
            goal_handle.abort()
            return result

        if not self._pilz.wait_for_server(timeout_sec=5.0):
            self._set_state("idle")
            result.success = False
            result.message = "/move_action server unavailable"
            goal_handle.abort()
            return result

        vel = goal.vel_scale if goal.vel_scale > 0.0 else self._default_vel
        acc = goal.acc_scale if goal.acc_scale > 0.0 else self._default_acc
        target_rad = [math.radians(d) for d in target_joints_deg]

        if not goal.dry_run:
            self._set_state("executing")
        fb.phase = "executing" if not goal.dry_run else "planning"
        goal_handle.publish_feedback(fb)

        pilz_result = self._pilz.plan_and_execute_joint(
            target_joints=target_rad, vel_scale=vel, acc_scale=acc, dry_run=goal.dry_run,
        )
        return self._finalize_result(goal_handle, pilz_result, fb)

    def _finalize_result(self, goal_handle, pilz_result, fb):
        result = MoveToPose.Result()
        result.success = pilz_result.success
        result.message = pilz_result.message
        result.planning_time_sec = pilz_result.planning_time
        result.execution_time_sec = pilz_result.execution_time

        if pilz_result.success:
            fb.phase = "executing"
            fb.progress = 1.0
            goal_handle.publish_feedback(fb)
            goal_handle.succeed()
        else:
            goal_handle.abort()

        self._set_state("idle")
        return result

    # ── TCP pose subscriber (latest pose 캐싱) ─────────────────────────

    def _on_tcp_pose(self, msg: PoseStamped) -> None:
        self._latest_tcp_pose = msg

    def _on_vision_pick_pose(self, msg: PoseStamped) -> None:
        self._latest_vision_pick_pose = msg
        self._latest_vision_pick_pose_at = time.monotonic()

    def _on_vision_pick_poses(self, msg: VisionPickPoseArray) -> None:
        self._latest_vision_pick_poses = msg
        self._latest_vision_pick_poses_at = time.monotonic()

    def _on_joint_state(self, msg: JointState) -> None:
        self._latest_joint_state = msg

    def _current_tcp_pose_base(self) -> "tuple[Optional[Pose], str]":
        latest = self._latest_tcp_pose
        if latest is None:
            return None, f"no {self._tcp_pose_topic} received"
        pose_in_base, tf_msg = self._resolver.transform_to_base_frame(latest)
        if pose_in_base is None:
            return None, f"{self._tcp_pose_topic} transform failed: {tf_msg}"
        return pose_in_base, tf_msg

    def _build_latest_vision_tcp_pose(
        self,
        *,
        approach_offset_z_mm: float,
    ) -> "tuple[Optional[Pose], str]":
        latest = self._latest_vision_pick_pose
        received_at = self._latest_vision_pick_pose_at
        latest_source = self._vision_pick_pose_topic

        latest_candidates = self._latest_vision_pick_poses
        candidates_received_at = self._latest_vision_pick_poses_at
        if latest_candidates is not None and candidates_received_at is not None:
            candidate_age_sec = time.monotonic() - float(candidates_received_at)
            candidates_are_recent = (
                self._vision_pose_max_age_sec <= 0.0
                or candidate_age_sec <= self._vision_pose_max_age_sec
            )
            if candidates_are_recent:
                candidate_pose, candidate_received_at, candidate_msg, candidate_authoritative = (
                    selected_vision_pick_pose_from_candidates(
                        latest_candidates,
                        candidates_received_at,
                        max_age_sec=self._vision_pose_max_age_sec,
                        now_monotonic=time.monotonic(),
                    )
                )
                if candidate_pose is not None:
                    latest = candidate_pose
                    received_at = candidate_received_at
                    latest_source = self._vision_pick_poses_topic
                elif candidate_authoritative:
                    return None, candidate_msg
                else:
                    self.get_logger().debug(candidate_msg)

                selection_state = str(latest_candidates.selection_state).strip().lower()
                selected_detections = [
                    detection for detection in latest_candidates.detections
                    if bool(getattr(detection, "selected", False))
                ]
                if (
                    not bool(latest_candidates.has_selection)
                    or selection_state in {"unselected", "lost"}
                    or not selected_detections
                ):
                    return None, (
                        "no selected vision block "
                        f"(selection_state={latest_candidates.selection_state!r})"
                    )
                if latest is not None:
                    selected_pose = selected_detections[0].pick_pose.pose
                    dx = latest.pose.position.x - selected_pose.position.x
                    dy = latest.pose.position.y - selected_pose.position.y
                    dz = latest.pose.position.z - selected_pose.position.z
                    pose_delta_m = math.sqrt(dx * dx + dy * dy + dz * dz)
                    if pose_delta_m > 0.03:
                        return None, (
                            "selected vision block pose mismatch "
                            f"(selected_label={latest_candidates.selected_label!r}, "
                            f"delta={pose_delta_m:.3f}m)"
                        )

        if latest is None or received_at is None:
            return None, (
                f"no publishable {self._vision_pick_poses_topic} selected pose "
                f"or {self._vision_pick_pose_topic} received"
            )

        now_monotonic = time.monotonic()
        age_sec = now_monotonic - float(received_at)
        if (
            self._vision_pose_max_age_sec > 0.0
            and age_sec > self._vision_pose_max_age_sec
        ):
            return None, (
                f"stale {latest_source} age={age_sec:.2f}s "
                f"max={self._vision_pose_max_age_sec:.2f}s"
            )

        pose_in_base, tf_msg = self._resolver.transform_to_base_frame(latest)
        if pose_in_base is None:
            return None, f"frame_transform_failed: {tf_msg}"

        normalized = PoseStamped()
        normalized.header.stamp = latest.header.stamp
        normalized.header.frame_id = self._base_frame
        normalized.pose = pose_in_base

        current_tcp_pose_base, current_tcp_status = self._current_tcp_pose_base()
        tcp_pose, msg = build_vision_approach_pose(
            normalized,
            received_at,
            base_frame=self._base_frame,
            approach_offset_z_mm=approach_offset_z_mm,
            max_age_sec=self._vision_pose_max_age_sec,
            now_monotonic=now_monotonic,
            current_tcp_pose_base=current_tcp_pose_base,
            current_tcp_pose_status=current_tcp_status,
            pose_topic_label=latest_source,
        )
        if tcp_pose is None:
            return None, msg
        return tcp_pose, f"{msg}; {tf_msg}"

    def _extract_joints_rad(self) -> list:
        """latest /joint_states에서 PilzClient의 표준 joint 순서로 추출.

        /joint_states는 publisher마다 순서가 다를 수 있어 name 기반 lookup.
        없으면 빈 리스트 — waypoint pose만 저장 (IK 우회 안 됨).
        """
        if self._latest_joint_state is None:
            return []
        std_order = (
            "shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
            "wrist_1_joint", "wrist_2_joint", "wrist_3_joint",
        )
        names = list(self._latest_joint_state.name)
        positions = list(self._latest_joint_state.position)
        if len(names) != len(positions):
            return []
        out = []
        for j in std_order:
            if j not in names:
                return []
            out.append(float(positions[names.index(j)]))
        return out

    # ── Freedrive service ──────────────────────────────────────────────

    def _on_set_freedrive(self, req, resp):
        """Freedrive 모드 toggle.

        진입은 motion_state == "idle"일 때만 허용. 모션 중 진입 요청은 거부.
        종료는 언제나 허용 (이미 비활성이면 idempotent).
        """
        if req.enable:
            if self._motion_state not in ("idle", "freedrive"):
                self.get_logger().warn(
                    f"set_freedrive(true) 거부 — motion_state={self._motion_state} "
                    f"(idle 일 때만 진입 가능)"
                )
                resp.success = False
                return resp
            ok, msg = self._freedrive_mgr.enter()
            if ok:
                self._set_state("freedrive")
            self.get_logger().info(f"set_freedrive(true) → success={ok} msg={msg}")
            resp.success = bool(ok)
            return resp
        else:
            ok, msg = self._freedrive_mgr.exit()
            # 종료 후 motion 가능 상태로 복귀.
            if self._motion_state == "freedrive":
                self._set_state("idle" if ok else "error")
            self.get_logger().info(f"set_freedrive(false) → success={ok} msg={msg}")
            resp.success = bool(ok)
            return resp

    # ── Waypoint services ──────────────────────────────────────────────

    def _on_save_waypoint(self, req, resp):
        """TCP, vision detection, or another waypoint를 yaml로 저장.

        SaveWaypoint.srv:
          string name, bool overwrite, string source
          --- bool success, geometry_msgs/Pose saved_pose

        source:
          - "" / "tcp": 현재 TCP pose + latest joint 저장 (기존 동작)
          - "vision:<label>": /vision/pick_poses label의 center_m 위치 저장
          - "waypoint:<name>": 기존 waypoint를 새 이름으로 복사
        """
        try:
            validate_name(req.name)
            source = parse_save_waypoint_source(getattr(req, "source", ""))
        except ValueError as exc:
            self.get_logger().warn(f"save_waypoint({req.name!r}) 실패: {exc}")
            resp.success = False
            return resp

        try:
            if source.kind == "tcp":
                latest = self._latest_tcp_pose
                if latest is None:
                    self.get_logger().warn(
                        f"save_waypoint({req.name!r}): "
                        f"{self._tcp_pose_topic} 아직 미수신"
                    )
                    resp.success = False
                    return resp

                pose_in_base, tf_msg = self._resolver.transform_to_base_frame(latest)
                if pose_in_base is None:
                    self.get_logger().warn(
                        f"save_waypoint({req.name!r}): frame 변환 실패 — {tf_msg}"
                    )
                    resp.success = False
                    return resp
                data = WaypointData.from_pose(
                    name=req.name,
                    pose=pose_in_base,
                    reference_frame=self._base_frame,
                    saved_joints_rad=self._extract_joints_rad(),
                    tcp_offset_xyz_mm=self._tcp_offset_xyz_mm,
                )
                source_msg = f"tcp [{tf_msg}]"
            elif source.kind == "vision":
                now_monotonic = time.monotonic()
                vision_pose, vision_msg = pose_stamped_from_vision_detection_center(
                    self._latest_vision_pick_poses,
                    source.value,
                    received_at=self._latest_vision_pick_poses_at,
                    max_age_sec=self._vision_pose_max_age_sec,
                    now_monotonic=now_monotonic,
                )
                if vision_pose is None:
                    self.get_logger().warn(
                        f"save_waypoint({req.name!r}): vision source 실패 — "
                        f"{vision_msg}"
                    )
                    resp.success = False
                    return resp
                pose_in_base, tf_msg = self._resolver.transform_to_base_frame(vision_pose)
                if pose_in_base is None:
                    self.get_logger().warn(
                        f"save_waypoint({req.name!r}): vision frame 변환 실패 — "
                        f"{tf_msg}"
                    )
                    resp.success = False
                    return resp
                normalized = PoseStamped()
                normalized.header.stamp = vision_pose.header.stamp
                normalized.header.frame_id = self._base_frame
                normalized.pose = pose_in_base
                current_tcp_pose_base, current_tcp_status = self._current_tcp_pose_base()
                pose_in_base, yaw_msg = build_vision_approach_pose(
                    normalized,
                    self._latest_vision_pick_poses_at,
                    base_frame=self._base_frame,
                    approach_offset_z_mm=0.0,
                    max_age_sec=self._vision_pose_max_age_sec,
                    now_monotonic=now_monotonic,
                    current_tcp_pose_base=current_tcp_pose_base,
                    current_tcp_pose_status=current_tcp_status,
                    pose_topic_label=self._vision_pick_poses_topic,
                )
                if pose_in_base is None:
                    self.get_logger().warn(
                        f"save_waypoint({req.name!r}): vision yaw 보정 실패 — "
                        f"{yaw_msg}"
                    )
                    resp.success = False
                    return resp
                data = WaypointData.from_pose(
                    name=req.name,
                    pose=pose_in_base,
                    reference_frame=self._base_frame,
                    saved_joints_rad=[],
                    tcp_offset_xyz_mm=self._tcp_offset_xyz_mm,
                )
                source_msg = f"vision:{source.value} [{vision_msg}; {yaw_msg}; {tf_msg}]"
            else:
                original = self._waypoint_storage.load(source.value)
                data = replace(
                    original,
                    name=req.name,
                    saved_at=datetime.now(timezone.utc)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z"),
                )
                pose_in_base = data.to_pose()
                source_msg = f"waypoint:{source.value}"

            self._waypoint_storage.save(data, overwrite=bool(req.overwrite))
        except (ValueError, FileExistsError, FileNotFoundError, PermissionError) as exc:
            self.get_logger().warn(f"save_waypoint({req.name!r}) 실패: {exc}")
            resp.success = False
            return resp
        resp.success = True
        resp.saved_pose = pose_in_base
        self.get_logger().info(
            f"save_waypoint({req.name!r}, source={source_msg}): "
            f"pos_mm={data.position_mm} rpy_deg={data.orientation_rpy_deg}"
        )
        return resp

    def _on_save_waypoint_from_joints(self, req, resp):
        """joint 6개(deg)를 받아 robot 안 움직이고 cartesian 계산 → yaml 저장.

        MoveIt /compute_fk (move_group default capability)로 가상 FK.
        결과 tool0 pose (base_link frame)에 TCP offset 적용해 TCP pose로 변환 후
        workspace check + WaypointData.from_pose로 yaml 저장.

        config가 비어있는 환경에서 LLM이 joint 6개로 home을 정의하는 시나리오용.
        SaveWaypoint와 동일한 yaml schema라 이후 MoveToWaypoint(name)로 그대로 사용 가능.
        """
        # 1. name 검증.
        try:
            validate_name(req.name)
        except ValueError as exc:
            resp.success = False
            resp.message = f"invalid_name: {exc}"
            return resp

        # 2. joint 길이/range 검증. URDF가 더 엄격하게 자동 차단하지만 명백한 invalid 빠르게 reject.
        if len(req.joints_deg) != 6:
            resp.success = False
            resp.message = f"joints_deg length must be 6 (got {len(req.joints_deg)})"
            return resp
        joint_range_deg = 360.0
        for i, d in enumerate(req.joints_deg):
            if abs(d) > joint_range_deg:
                resp.success = False
                resp.message = (
                    f"joint[{i}]={d}deg out of ±{joint_range_deg}deg range"
                )
                return resp

        # 3. /compute_fk 가용성. MoveIt move_group이 안 떠 있으면 reject.
        if not self._compute_fk_cli.service_is_ready():
            if not self._compute_fk_cli.wait_for_service(timeout_sec=2.0):
                resp.success = False
                resp.message = "compute_fk service unavailable (MoveIt move_group not running?)"
                return resp

        # 4. compute_fk 호출. base_link frame, tool0 link.
        joint_names_ur = [
            "shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
            "wrist_1_joint", "wrist_2_joint", "wrist_3_joint",
        ]
        joints_rad = [deg_to_rad(d) for d in req.joints_deg]
        fk_req = GetPositionFK.Request()
        fk_req.header.frame_id = self._base_frame
        fk_req.fk_link_names = ["tool0"]
        fk_req.robot_state.joint_state.name = joint_names_ur
        fk_req.robot_state.joint_state.position = joints_rad

        fut = self._compute_fk_cli.call_async(fk_req)
        deadline = time.monotonic() + 2.0
        while not fut.done():
            if time.monotonic() > deadline:
                resp.success = False
                resp.message = "compute_fk timeout (2s)"
                return resp
            time.sleep(0.02)
        fk_resp = fut.result()
        if fk_resp is None:
            resp.success = False
            resp.message = "compute_fk no response"
            return resp
        if fk_resp.error_code.val != fk_resp.error_code.SUCCESS:
            resp.success = False
            resp.message = f"compute_fk_failed: error_code={fk_resp.error_code.val}"
            return resp
        if not fk_resp.pose_stamped:
            resp.success = False
            resp.message = "compute_fk returned empty pose_stamped"
            return resp

        # 5. tool0 pose (base_link frame) → TCP pose. base_link vs base(URScript) 함정:
        #    compute_fk가 ROS base_link로 반환 → 이미 우리 작업 frame (transform 불필요).
        #    펜던트 화면(URScript "base")과 비교 시 X/Y 부호 반전 자연스러움.
        tool0_pose = fk_resp.pose_stamped[0].pose
        tcp_pose = self._resolver.tool0_pose_to_tcp(tool0_pose)

        # 6. workspace check — TCP frame, offset 적용된 z. 사용자 핵심 요청.
        ok, ws_msg = check_target_in_workspace(tcp_pose, self._workspace)
        if not ok:
            resp.success = False
            resp.message = f"workspace_violation: {ws_msg}"
            return resp

        # 7. yaml 저장. cartesian + joint 둘 다 박힘 (기존 SaveWaypoint와 동일 schema).
        try:
            data = WaypointData.from_pose(
                name=req.name,
                pose=tcp_pose,
                reference_frame=self._base_frame,
                saved_joints_rad=joints_rad,
                tcp_offset_xyz_mm=self._tcp_offset_xyz_mm,
            )
            self._waypoint_storage.save(data, overwrite=bool(req.overwrite))
        except (ValueError, FileExistsError, FileNotFoundError, PermissionError) as exc:
            self.get_logger().warn(
                f"save_waypoint_from_joints({req.name!r}) 실패: {exc}"
            )
            resp.success = False
            resp.message = f"save_failed: {exc}"
            return resp

        resp.success = True
        resp.saved_pose = tcp_pose
        resp.message = (
            f"saved {req.name!r}: pos_mm={data.position_mm} "
            f"rpy_deg={data.orientation_rpy_deg} joints_deg={list(req.joints_deg)}"
        )
        self.get_logger().info(resp.message)
        return resp

    def _on_list_waypoints(self, req, resp):
        """저장된 waypoint name 목록 (사전순)."""
        try:
            resp.names = self._waypoint_storage.list_names()
        except OSError as exc:
            self.get_logger().warn(f"list_waypoints 실패: {exc}")
            resp.names = []
        return resp

    def _on_move_to_waypoint(self, req, resp):
        """저장된 waypoint 또는 직접 PoseStamped로 PTP 이동.

        MoveToWaypoint.srv:
          string waypoint_name           # 저장된 yaml 이름
          geometry_msgs/PoseStamped target_pose  # vision 등 직접 좌표
          float64 vel_scale, acc_scale
          --- bool success, string message

        분기:
        - waypoint_name == vision 예약 이름 → /vision/pick_pose 기반 approach 경로
        - waypoint_name 채움 + target_pose.frame_id 비어있음 → 기존 yaml load 경로
        - waypoint_name 비움 + target_pose.frame_id 채움 → 직접 좌표 (vision picking)
        - 둘 다 채움 / 둘 다 비움 → reject
        """
        if self._motion_state != "idle":
            resp.success = False
            resp.message = f"reject: motion_state={self._motion_state} (idle 만 허용)"
            return resp

        has_name = bool(req.waypoint_name)
        has_pose = bool(req.target_pose.header.frame_id)
        if has_name and has_pose:
            resp.success = False
            resp.message = "reject: waypoint_name과 target_pose 둘 다 채워짐 (하나만)"
            return resp
        if not has_name and not has_pose:
            resp.success = False
            resp.message = "reject: waypoint_name과 target_pose 둘 다 비어있음"
            return resp

        if has_name:
            if req.waypoint_name == self._vision_virtual_waypoint_name:
                tcp_pose, msg = self._build_latest_vision_tcp_pose(
                    approach_offset_z_mm=self._vision_approach_offset_z_mm,
                )
                if tcp_pose is None:
                    resp.success = False
                    resp.message = f"vision_waypoint_failed: {msg}"
                    return resp
                pose = self._resolver.base_pose_to_tool0(tcp_pose)
                source_label = f"vision:{self._vision_virtual_waypoint_name}"
                check_pose = tcp_pose
            else:
                # 저장된 yaml 경로 — mm/deg → tool0 변환은 frame_resolver.resolve가 처리.
                try:
                    data = self._waypoint_storage.load(req.waypoint_name)
                except (ValueError, FileNotFoundError) as exc:
                    resp.success = False
                    resp.message = f"load_failed: {exc}"
                    return resp
                # Joint PTP 우선 — saved_joints_deg(freedrive 실측 관절값)가 있으면
                # pose IK를 우회한다. pose 경로는 매 호출 IK를 다시 풀어 8-solution
                # 중 출발 자세 의존적으로 하나를 골라(ISSUE-2) 도달 자세가 비결정적
                # 이고 방향에 따라 plan이 실패하기도 한다(예: right→left). saved_joints
                # 는 robot이 freedrive로 실제 도달했던 관절값이라 결정적·항상 도달
                # 가능. program_runner의 use_joint_goal 분기와 동일 정책 — workspace
                # check skip도 동일(실측 자세라 capture 시점 기준 보장).
                if data.saved_joints_deg and len(data.saved_joints_deg) == 6:
                    vel = req.vel_scale if req.vel_scale > 0.0 else self._default_vel
                    acc = req.acc_scale if req.acc_scale > 0.0 else self._default_acc
                    joints_rad = [deg_to_rad(d) for d in data.saved_joints_deg]
                    self._set_state("executing")
                    try:
                        pilz_result = self._pilz.plan_and_execute_joint(
                            target_joints=joints_rad,
                            vel_scale=vel, acc_scale=acc, dry_run=False,
                        )
                    finally:
                        self._set_state("idle")
                    resp.success = bool(pilz_result.success)
                    resp.message = pilz_result.message
                    self.get_logger().info(
                        f"move_to_waypoint(name:{req.waypoint_name}, joint): "
                        f"success={resp.success} msg={resp.message}"
                    )
                    return resp
                # saved_joints 없음 (구 waypoint / vision 캡처 등) → 기존 pose 경로.
                pos_vec = Vector3(
                    x=float(data.position_mm[0]),
                    y=float(data.position_mm[1]),
                    z=float(data.position_mm[2]),
                )
                rpy_vec = Vector3(
                    x=float(data.orientation_rpy_deg[0]),
                    y=float(data.orientation_rpy_deg[1]),
                    z=float(data.orientation_rpy_deg[2]),
                )
                # yaml의 reference_frame 라벨 신뢰. capture 시점에 변환된 좌표 그대로
                # 보존되며, resolve dispatcher가 "base"/"base_link" 분기 처리.
                # 과거(~2026-05-18)에는 "base"로 강제 호출해 base_link 라벨 yaml이
                # base→base_link 변환 한 번 더 거쳐 robot이 부호 반전 위치로 이동했음.
                pose, msg = self._resolver.resolve(
                    data.reference_frame, pos_vec, rpy_vec
                )
                if pose is None:
                    resp.success = False
                    resp.message = f"resolve_failed: {msg}"
                    return resp
                source_label = f"name:{req.waypoint_name}"
                # workspace check는 base_link TCP frame 기준이므로 여기서는 tool0가 아닌
                # TCP 위치를 다시 만들어 검사할 필요 — 기존 코드가 pose(=tool0)로 검사하던
                # 흐름을 유지 (그 자체로 의도된 동작이라 변경 없음).
                check_pose = pose
        else:
            # 직접 PoseStamped 경로 — vision 통합. 어떤 frame이든 base_link로 정규화 후
            # tool0로 변환. transform_to_base_frame은 frame_id가 이미 base_link면 noop.
            pose_in_base, tf_msg = self._resolver.transform_to_base_frame(req.target_pose)
            if pose_in_base is None:
                resp.success = False
                resp.message = f"frame_transform_failed: {tf_msg}"
                return resp
            pose = self._resolver.base_pose_to_tool0(pose_in_base)
            source_label = f"pose:{req.target_pose.header.frame_id}"
            # 직접 좌표 모드의 workspace check는 TCP frame (base_link) 기준으로 수행.
            # vision이 보낸 좌표 자체가 사용자 의도한 TCP 위치이므로 의미 일관.
            check_pose = pose_in_base

        ok, ws_msg = check_target_in_workspace(check_pose, self._workspace)
        if not ok:
            resp.success = False
            resp.message = f"workspace_violation: {ws_msg}"
            return resp

        vel = req.vel_scale if req.vel_scale > 0.0 else self._default_vel
        acc = req.acc_scale if req.acc_scale > 0.0 else self._default_acc

        self._set_state("executing")
        try:
            pilz_result = self._pilz.plan_and_execute(
                target_pose=pose, motion_type="PTP",
                vel_scale=vel, acc_scale=acc, dry_run=False,
            )
        finally:
            self._set_state("idle")

        resp.success = bool(pilz_result.success)
        resp.message = pilz_result.message
        self.get_logger().info(
            f"move_to_waypoint({source_label}): success={resp.success} msg={resp.message}"
        )
        return resp

    # ── Program save / list services ───────────────────────────────────

    def _on_save_program(self, req, resp):
        """pickplace 패턴 program을 자동 생성해 yaml로 저장.

        SaveProgram.srv: name, source_waypoint, target_waypoint,
                         approach_offset_z_mm, home_waypoint, overwrite
                         --- success, message.

        생성되는 program:
          setup:    PTP to home
          loop × N: src_approach → src LIN → grip → src_approach
                    → tgt_approach → tgt LIN → place → tgt_approach
          teardown: PTP to home
        repeat은 run_program 호출 시 인자로.

        source/target waypoint가 storage에 없어도 저장은 가능 (run 시점에 검증).
        """
        # 0이면 노드 default 사용. >0이면 그 값 (program 단위 default).
        default_vel = (
            float(req.default_vel_scale)
            if req.default_vel_scale > 0.0 else self._default_vel
        )
        default_acc = (
            float(req.default_acc_scale)
            if req.default_acc_scale > 0.0 else self._default_acc
        )
        try:
            program = build_pickplace_program(
                name=req.name,
                source_waypoint=req.source_waypoint,
                target_waypoint=req.target_waypoint,
                approach_offset_z_mm=float(req.approach_offset_z_mm),
                home_waypoint=req.home_waypoint or "",
                default_vel_scale=default_vel,
                default_acc_scale=default_acc,
                grip_width_mm=float(req.grip_width_mm),
                release_width_mm=float(req.release_width_mm),
                grip_force_n=float(req.grip_force_n),
            )
            self._program_storage.save(program, overwrite=bool(req.overwrite))
        except (ValueError, FileExistsError, FileNotFoundError, PermissionError) as exc:
            self.get_logger().warn(f"save_program({req.name!r}) 실패: {exc}")
            resp.success = False
            resp.message = f"save_failed: {exc}"
            return resp
        resp.success = True
        # template steps에 박힌 실제 width/force 값 (sanity check용).
        grip_step = next(
            (s for s in program.loop_steps if s.action == "gripper_close"), None,
        )
        release_step = next(
            (s for s in program.loop_steps if s.action == "gripper_open"), None,
        )
        resp.message = (
            f"saved program {req.name!r}: "
            f"src={program.source_waypoint} tgt={program.target_waypoint} "
            f"home={program.home_waypoint} z_offset_mm={program.approach_offset_z_mm} "
            f"grip_w={grip_step.width_mm if grip_step else None}mm "
            f"release_w={release_step.width_mm if release_step else None}mm "
            f"grip_force={grip_step.force_n if grip_step else None}N"
        )
        self.get_logger().info(resp.message)
        return resp

    def _on_list_programs(self, req, resp):
        """저장된 program name 목록 (사전순)."""
        try:
            resp.names = self._program_storage.list_names()
        except OSError as exc:
            self.get_logger().warn(f"list_programs 실패: {exc}")
            resp.names = []
        return resp

    # ── Program run service ────────────────────────────────────────────

    def _resolve_pose_override(self, ps: PoseStamped) -> "tuple[Optional[Pose], str]":
        """RunProgram의 source/target_pose_override → base_link frame Pose.

        frame_id 비어있으면 sentinel (override 미사용) → (None, "noop").
        TF 변환 실패 시 (None, "error: ...").
        성공 시 (Pose, "ok ...").
        """
        if not ps.header.frame_id:
            return None, "noop"
        pose_in_base, tf_msg = self._resolver.transform_to_base_frame(ps)
        if pose_in_base is None:
            return None, f"error: {tf_msg}"
        return pose_in_base, f"ok ({tf_msg})"

    def _on_run_program(self, req, resp):
        """저장된 program을 실행. repeat_count 만큼 반복.

        RunProgram.srv: string program_name, uint32 repeat_count,
                        float64 vel/acc_scale_override,
                        geometry_msgs/PoseStamped source/target_pose_override
                        --- bool success, string message, uint32 steps_executed.

        source/target_pose_override (vision 통합):
          program의 source_waypoint / target_waypoint와 매칭되는 모든 step에서 yaml load
          대신 이 pose 사용. frame_id 비어있으면 미사용. yaml은 dirty해지지 않음.

        cancel은 motion_state가 'cancelling'/'error'로 바뀌면 step 사이에서 중단.
        motion 중인 step의 abort는 estop 핸들러의 PilzClient.cancel_current()가 처리.
        """
        if self._motion_state != "idle":
            resp.success = False
            resp.message = f"reject: motion_state={self._motion_state} (idle 만 허용)"
            resp.steps_executed = 0
            return resp

        # PoseStamped override → base_link Pose 정규화. frame_id 비면 None.
        source_pose, src_msg = self._resolve_pose_override(req.source_pose_override)
        if src_msg.startswith("error:"):
            resp.success = False
            resp.message = f"source_override_{src_msg}"
            resp.steps_executed = 0
            return resp
        target_pose, tgt_msg = self._resolve_pose_override(req.target_pose_override)
        if tgt_msg.startswith("error:"):
            resp.success = False
            resp.message = f"target_override_{tgt_msg}"
            resp.steps_executed = 0
            return resp

        try:
            program = self._program_storage.load(req.program_name)
        except (ValueError, FileNotFoundError) as exc:
            resp.success = False
            resp.message = f"load_failed: {exc}"
            resp.steps_executed = 0
            return resp

        if program.target_waypoint == self._vision_virtual_waypoint_name:
            resp.success = False
            resp.message = (
                "target_vision_waypoint_unsupported: "
                f"target_waypoint={self._vision_virtual_waypoint_name!r}; "
                "예약 이름은 source 자동 override 전용입니다"
            )
            resp.steps_executed = 0
            return resp

        if (
            source_pose is None
            and program.source_waypoint == self._vision_virtual_waypoint_name
        ):
            source_pose, vision_msg = self._build_latest_vision_tcp_pose(
                approach_offset_z_mm=0.0,
            )
            if source_pose is None:
                resp.success = False
                resp.message = f"vision_source_override_failed: {vision_msg}"
                resp.steps_executed = 0
                return resp
            self.get_logger().info(
                f"run_program({req.program_name!r}): "
                f"source_waypoint={self._vision_virtual_waypoint_name!r} "
                f"auto override from {self._vision_pick_pose_topic}: {vision_msg}"
            )

        self._set_state("running_program")
        try:
            result = self._program_runner.run(
                program_name=req.program_name,
                repeat_count=int(req.repeat_count),
                cancel_check_fn=lambda: self._motion_state in ("cancelling", "error"),
                vel_scale_override=float(req.vel_scale_override),
                acc_scale_override=float(req.acc_scale_override),
                source_pose_override=source_pose,
                target_pose_override=target_pose,
            )
        finally:
            # estop이 'cancelling'/'error'로 set한 경우 그 상태 유지 (recover까지).
            if self._motion_state == "running_program":
                self._set_state("idle")

        resp.success = bool(result.success)
        resp.message = result.message
        resp.steps_executed = int(result.steps_executed)
        self.get_logger().info(
            f"run_program({req.program_name!r} x{req.repeat_count}): "
            f"success={resp.success} steps={resp.steps_executed} msg={resp.message}"
        )
        return resp

    # ── Emergency stop service ─────────────────────────────────────────

    def _on_emergency_stop(self, req, resp):
        """음성/외부 트리거 정지.

        세 가지 채널 동시 호출 (race로 가장 빠른 게 이김):
          1. urscript_interface 토픽으로 stopj() — 가장 빠름 (~ms). robot 펌웨어가
             직접 받아 감속. graceful 인자에 따라 deceleration 다름.
          2. MoveGroup goal cancel — best-effort. timing race로 늦을 수도.
          3. Dashboard stop — program kill. urscript stopj가 robot 자체 종료시킴.

        정지 후 다음 명령 받으려면 /ur5/ext/recover 호출 (program play 등).

        latency 진단: handler 내부 stage별 timestamp + ROS time(rcl)을 로깅. ROS2 layer
        jitter (handler 진입 vs stopj publish 간격, 그리고 service request 도착 vs
        handler 진입 간격)를 측정하기 위해.
        """
        # Phase 3 measurement — handler 진입 시점 기록 (ROS time + monotonic 둘 다)
        t_enter = time.monotonic()
        ros_t_enter = self.get_clock().now().nanoseconds * 1e-9

        # Freedrive 활성 중이면 publish timer 즉시 중단 (switch_controller는 호출 X).
        # estop 응답 latency 악화 방지. 정상 controller 복귀는 recover 흐름에 위임.
        if self._freedrive_mgr.is_active():
            self._freedrive_mgr.force_exit_no_block()

        decel = self._stop_decel_graceful if req.graceful else self._stop_decel_hard
        self.get_logger().warn(
            f"emergency_stop graceful={req.graceful} source={req.source!r} "
            f"decel={decel} rad/s^2 ros_t={ros_t_enter:.6f}"
        )

        # 1) URScript stopj push — 가장 빠른 채널
        cmd = f"stopj({decel})\n"
        self._urscript_pub.publish(String(data=cmd))
        t_stopj = time.monotonic()

        # 2) MoveGroup goal cancel (best-effort)
        self._pilz.cancel_current()
        t_cancel = time.monotonic()

        # 3) Dashboard stop fallback (urscript_interface 미가용 시 대비)
        if self._dashboard_stop_cli.service_is_ready():
            self._dashboard_stop_cli.call_async(Trigger.Request())
        t_dash = time.monotonic()

        self._set_state("cancelling")
        resp.acknowledged = True

        # latency breakdown — handler 내부에서 각 단계까지 걸린 시간 (ms)
        # stopj_publish가 robot 정지 시작에 가장 영향. 나머지는 redundant fallback.
        self.get_logger().info(
            f"estop latency(ms): "
            f"enter→stopj={(t_stopj - t_enter) * 1000:.2f} "
            f"stopj→cancel={(t_cancel - t_stopj) * 1000:.2f} "
            f"cancel→dash={(t_dash - t_cancel) * 1000:.2f} "
            f"handler_total={(t_dash - t_enter) * 1000:.2f}"
        )
        return resp

    # ── Recover service (estop / protective stop 복구) ─────────────────

    def _on_recover(self, req, resp):
        """정지 후 다음 명령 받을 수 있도록 복구 (Phase 3 결정적 흐름).

        흐름:
          1. snapshot_state(before-unlock)  — 진단
          2. unlock_protective_stop         — PROTECTIVE_STOP 해제
          3. (옵션) force_stop_before_play  — idempotent play 회피용
          4. snapshot_state(before-play)    — 진단
          5. dashboard play                 — External Control program 재시작
          6. wait robot_program_running=true — controller_stopper의 STRICT activate trigger
                                                관찰. 1.5초 sleep을 deterministic 신호로 대체.
          7. (옵션) explicit switch_controller — controller_stopper 자동 활성 실패 시 fallback
          8. snapshot_state(after-wait)     — 진단
          9. 상태 복구 + 응답
        """
        # Step A: unlock 직전 상태 진단
        self._snapshot_state("before-unlock")

        # 1) unlock_protective_stop
        ok_unlock, msg_unlock = self._call_trigger(
            self._dashboard_unlock_cli, self._dashboard_unlock_path, timeout_sec=3.0
        )

        # 2) (옵션) play 직전 dashboard stop으로 false 강제 (idempotent play 회피)
        ok_fs, msg_fs = self._maybe_force_stop_before_play()

        # Step A: play 직전 상태 진단
        self._snapshot_state("before-play")

        # 3) dashboard play
        ok_play, msg_play = self._call_trigger(
            self._dashboard_play_cli, self._dashboard_play_path, timeout_sec=3.0
        )

        # 4) deterministic wait — robot_program_running false→true 전이가 controller_stopper의
        #    STRICT activate를 trigger. 이 전이 관찰을 recover 응답의 보장 기준으로.
        ok_rpr = self._wait_robot_program_running(True, self._recover_rpr_timeout)

        # 5) (옵션) controller_stopper 자동 활성 실패 시 fallback — default 비활성
        ok_sw, msg_sw = (True, "skip(disabled)")
        if ok_rpr:
            ok_sw, msg_sw = self._maybe_explicit_switch_controller()

        # 6) legacy fallback wait — Step B 적용 후 default 0.0이라 noop. 호환성 위해 유지.
        if self._recover_post_wait > 0:
            time.sleep(self._recover_post_wait)

        # Step A: 종료 직전 상태 진단
        self._snapshot_state("after-wait")

        # 상태 복구
        if self._motion_state in ("error", "cancelling"):
            self._set_state("idle")

        # 노드 로그에 상세 내용 (자세한 dashboard error 등은 여기에). 응답 message는
        # 짧은 form (RMW 송신 안정성 위해).
        self.get_logger().warn(
            f"recover detail: unlock={ok_unlock}({msg_unlock}) "
            f"force_stop={ok_fs}({msg_fs}) play={ok_play}({msg_play}) "
            f"rpr_true={ok_rpr} switch={ok_sw}({msg_sw})"
        )

        # 성공 기준: unlock + program_running=true 전이 관찰. 후자는 controller_stopper의
        # STRICT activate를 보장하거나 이미 active 상태라는 의미 (정상 idle 케이스).
        # ok_play=False는 정상 idle에서 idempotent fail이라 정보로만 — success 판정 X.
        success = ok_unlock and ok_rpr
        if not ok_rpr:
            resp.success = False
            resp.message = (
                "FAIL rpr_timeout: robot_program_running stayed false. "
                "Press pendant Play button."
            )
        else:
            resp.success = bool(success)
            # 짧은 ASCII-only summary. dashboard 응답 raw text는 노드 로그에만.
            tag = "OK" if success else "PARTIAL"
            flags = (
                f"unlock={int(ok_unlock)} play={int(ok_play)} "
                f"rpr={int(ok_rpr)} fstop={int(ok_fs)} switch={int(ok_sw)}"
            )
            resp.message = f"{tag} {flags}"
        self.get_logger().warn(f"recover 완료: {resp.message}")
        return resp

    def _call_trigger(self, client, path, timeout_sec):
        """Trigger 형식 dashboard service 동기 호출. (success, message) 반환.

        주의: rclpy.spin_until_future_complete를 service handler 안에서 호출하면
        MultiThreadedExecutor의 진행 중 spin과 nested로 진입해 deadlock 또는
        callback 응답 hang을 야기. → 단순 polling으로 future.done() 체크. 별도
        thread의 executor가 자동으로 future를 update함.
        """
        if not client.service_is_ready():
            return False, f"{path} 미가용"
        fut = client.call_async(Trigger.Request())
        deadline = time.monotonic() + timeout_sec
        while not fut.done():
            if time.monotonic() > deadline:
                return False, f"{path} timeout ({timeout_sec}s)"
            time.sleep(0.05)
        r = fut.result()
        if r is None:
            return False, f"{path} 응답 None"
        return bool(r.success), str(r.message)

    def _call_service_polled(self, client, request, timeout_sec):
        """`_call_trigger`의 일반화. Trigger 외 srv에도 nested-spin 회피 polling.

        반환: (ok: bool, response | None). ok=False면 미가용 또는 timeout.
        diagnostic 용도라 polling 단위 20ms로 짧게.
        """
        if not client.service_is_ready():
            return False, None
        fut = client.call_async(request)
        deadline = time.monotonic() + timeout_sec
        while not fut.done():
            if time.monotonic() > deadline:
                return False, None
            time.sleep(0.02)
        return True, fut.result()

    # ── 진단 fetch 헬퍼 ────────────────────────────────────────────────

    def _fetch_robot_mode(self) -> str:
        ok, resp = self._call_service_polled(
            self._dash_get_robot_mode_cli, GetRobotMode.Request(), self._diag_timeout,
        )
        if not ok or resp is None:
            return "UNAVAIL"
        m = int(resp.robot_mode.mode)
        return f"{_ROBOT_MODE_NAMES.get(m, 'UNKNOWN')}({m})"

    def _fetch_program_state(self) -> str:
        ok, resp = self._call_service_polled(
            self._dash_get_program_state_cli, GetProgramState.Request(), self._diag_timeout,
        )
        if not ok or resp is None:
            return "UNAVAIL"
        # ProgramState.state는 string ("STOPPED" / "PLAYING" / "PAUSED")
        return str(resp.state.state)

    def _fetch_safety_mode(self) -> str:
        ok, resp = self._call_service_polled(
            self._dash_get_safety_mode_cli, GetSafetyMode.Request(), self._diag_timeout,
        )
        if not ok or resp is None:
            return "UNAVAIL"
        m = int(resp.safety_mode.mode)
        return f"{_SAFETY_MODE_NAMES.get(m, 'UNKNOWN')}({m})"

    def _fetch_motion_controller_state(self) -> str:
        ok, resp = self._call_service_polled(
            self._cm_list_cli, ListControllers.Request(), self._diag_timeout,
        )
        if not ok or resp is None:
            return "UNAVAIL"
        for c in resp.controller:
            if c.name == self._motion_controller_name:
                return str(c.state)
        return "missing"

    def _snapshot_state(self, label: str) -> dict:
        """robot_mode + program_state + safety_mode + motion controller 상태를 한 번에 조회.

        한 줄 INFO 로그 + dict 반환. 자동 결정 로직은 호출자가 결정.
        """
        snap = {
            "label": label,
            "robot_mode": self._fetch_robot_mode(),
            "program_state": self._fetch_program_state(),
            "safety_mode": self._fetch_safety_mode(),
            "controller": self._fetch_motion_controller_state(),
        }
        self.get_logger().info(
            f"recover[{snap['label']}] robot={snap['robot_mode']} "
            f"prog={snap['program_state']} safety={snap['safety_mode']} "
            f"ctrl={self._motion_controller_name}:{snap['controller']}"
        )
        return snap

    # ── robot_program_running 기반 결정적 wait (Phase 3 Step B) ────────

    def _on_robot_program_running(self, msg: Bool) -> None:
        new_val = bool(msg.data)
        if self._rpr_value != new_val:
            self._rpr_last_change_t = time.monotonic()
            self.get_logger().info(
                f"robot_program_running: {self._rpr_value} -> {new_val}"
            )
            self._rpr_value = new_val

    def _wait_robot_program_running(self, expected: bool, timeout_sec: float) -> bool:
        """robot_program_running == expected 될 때까지 polling. service handler 안 nested-spin
        회피 위해 sleep polling. callback이 _cancel_cbg(Reentrant)에서 돌아가 안전.
        """
        deadline = time.monotonic() + max(0.0, timeout_sec)
        while True:
            if self._rpr_value is expected:
                return True
            if time.monotonic() > deadline:
                return False
            time.sleep(0.05)

    def _maybe_force_stop_before_play(self):
        """play 직전 dashboard stop을 호출해 robot_program_running false 강제.

        idempotent play 회피용. 옵션 (default off). 이미 false거나 미수신 상태면 skip.
        반환: (ok: bool, msg: str).
        """
        if not self._recover_force_stop:
            return True, "skip(disabled)"
        if self._rpr_value is False:
            return True, "skip(already_false)"
        if self._rpr_value is None:
            return True, "skip(unknown_topic)"
        ok, msg = self._call_trigger(
            self._dashboard_stop_cli, self._dashboard_stop_path, timeout_sec=2.0,
        )
        if not ok:
            return False, f"stop_call_failed: {msg}"
        # false 도달 settle. 못 받아도 진행은 하되 경고만.
        if not self._wait_robot_program_running(False, self._recover_force_stop_settle):
            return True, "stop_called_but_false_not_observed"
        return True, "stop_observed_false"

    def _maybe_explicit_switch_controller(self):
        """fallback — controller_stopper 자동 활성이 실패한 경우만 BEST_EFFORT activate.

        controller_stopper의 STRICT activate와 race 회피 위해 settle 후 호출.
        반환: (ok: bool, msg: str).
        """
        if not self._recover_use_switch:
            return True, "skip(disabled)"
        ctrl = self._fetch_motion_controller_state()
        if ctrl == "active":
            return True, "skip(already_active)"
        time.sleep(self._recover_switch_delay)
        req = SwitchController.Request()
        req.activate_controllers = [self._motion_controller_name]
        req.strictness = SwitchController.Request.BEST_EFFORT
        req.activate_asap = True
        ok, resp = self._call_service_polled(self._cm_switch_cli, req, timeout_sec=2.0)
        if not ok or resp is None:
            return False, "switch_controller_unreachable"
        return bool(resp.ok), f"switch_controller ok={resp.ok}"


    # ── SafetyMode subscriber (protective stop 자동 감지) ──────────────

    def _on_safety_mode(self, msg):
        if msg.mode == self._last_safety:
            return
        self._last_safety = msg.mode
        if msg.mode == SafetyMode.PROTECTIVE_STOP:
            self.get_logger().error(
                "PROTECTIVE_STOP 감지 → 진행 액션 cancel. "
                "복구는 /ur5/ext/recover 호출 또는 펜던트 ▶."
            )
            if self._freedrive_mgr.is_active():
                self._freedrive_mgr.force_exit_no_block()
            self._pilz.cancel_current()
            self._set_state("error")
        elif msg.mode == SafetyMode.NORMAL:
            if self._motion_state == "error":
                self._set_state("idle")

    # ── Motion state publisher ─────────────────────────────────────────

    def _set_state(self, state: str) -> None:
        self._motion_state = state
        self._state_pub.publish(String(data=state))


def main() -> None:
    rclpy.init()
    node = ExtControlNode()
    # 10 threads: motion (mutex) + estop/recover/safety/freedrive/tcp_pose/diagnostic clients/sub
    # (reentrant) + action server internal goal/cancel/result 처리 + RMW response 송신 dispatch 여유.
    # ROS2 humble의 action server send_*_response가 가끔 RMW timeout 일으키는 race를
    # 줄이기 위해 thread pool 여유 확보 (근본 fix 아니지만 mitigation).
    executor = MultiThreadedExecutor(num_threads=10)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
