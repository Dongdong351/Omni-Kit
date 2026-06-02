"""StateCache — ROS state subscribe + 캐싱 + 전이 콜백 격리.

WebBridgeNode는 cache 객체에서 latest 상태만 읽고, motion/safety 전이가 일어나면
등록된 콜백이 호출되어 evt publish를 트리거한다.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

from rclpy.callback_groups import CallbackGroup
from rclpy.node import Node
from rclpy.qos import (
    HistoryPolicy,
    QoSDurabilityPolicy,
    QoSProfile,
    QoSReliabilityPolicy,
)

from geometry_msgs.msg import PoseStamped
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from ur_dashboard_msgs.msg import SafetyMode

from .geometry import quat_to_rpy_deg


# UR joint 표준 순서 — /joint_states publisher마다 순서가 달라 name 기반 lookup.
_JOINT_STD_ORDER: Tuple[str, ...] = (
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint",
)


class StateCache:
    """ROS state subscribe → 캐싱. 전이 시 등록된 콜백 호출.

    public:
      latest_pose_mm_deg  — (x_mm, y_mm, z_mm, roll_deg, pitch_deg, yaw_deg) or None
      latest_joints_deg   — {"j1": deg, ..., "j6": deg} (j6 미만은 누락 가능)
      motion_state        — str ('idle', 'executing', 'freedrive', 'error', ...)
      safety_mode_id      — int (1=NORMAL ... 13). 0=미수신
      has_robot_data      — pose 또는 joints 데이터 1개라도 수신했는지

      on_motion_change    — List[Callable[[prev: str, new: str], None]]
      on_safety_change    — List[Callable[[prev_id: int, new_id: int], None]]
    """

    def __init__(
        self,
        node: Node,
        joint_topic: str,
        tcp_topic: str,
        motion_topic: str,
        safety_topic: str,
        cbg: CallbackGroup,
    ):
        self._node = node
        self._latest_joints: Optional[Dict[str, float]] = None
        self._latest_pose_mm_deg: Optional[Tuple[float, float, float, float, float, float]] = None
        self._motion_state: str = "unknown"
        self._safety_mode_id: int = 0

        self.on_motion_change: List[Callable[[str, str], None]] = []
        self.on_safety_change: List[Callable[[int, int], None]] = []

        # /joint_states, /tcp_pose는 controller_manager update rate(~500Hz)로 publish —
        # backlog 회피 위해 BEST_EFFORT + depth=1.
        fast_qos = QoSProfile(
            depth=1,
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            durability=QoSDurabilityPolicy.VOLATILE,
            history=HistoryPolicy.KEEP_LAST,
        )
        node.create_subscription(
            JointState, joint_topic, self._on_joint_state, fast_qos, callback_group=cbg,
        )
        node.create_subscription(
            PoseStamped, tcp_topic, self._on_tcp_pose, fast_qos, callback_group=cbg,
        )
        node.create_subscription(
            String, motion_topic, self._on_motion_state, 10, callback_group=cbg,
        )
        node.create_subscription(
            SafetyMode, safety_topic, self._on_safety_mode, 10, callback_group=cbg,
        )

    # ── public read-only ──────────────────────────────────────────────

    @property
    def latest_pose_mm_deg(self) -> Optional[Tuple[float, float, float, float, float, float]]:
        return self._latest_pose_mm_deg

    @property
    def latest_joints_deg(self) -> Dict[str, float]:
        if self._latest_joints is None:
            return {}
        joints_deg: Dict[str, float] = {}
        for i, name in enumerate(_JOINT_STD_ORDER, start=1):
            v = self._latest_joints.get(name)
            if v is not None:
                joints_deg[f"j{i}"] = round(math.degrees(v), 3)
        return joints_deg

    @property
    def motion_state(self) -> str:
        return self._motion_state

    @property
    def safety_mode_id(self) -> int:
        return self._safety_mode_id

    @property
    def has_robot_data(self) -> bool:
        return self._latest_pose_mm_deg is not None or self._latest_joints is not None

    # ── ROS callbacks ─────────────────────────────────────────────────

    def _on_joint_state(self, msg: JointState) -> None:
        if len(msg.name) != len(msg.position):
            return
        # name→position(rad) dict로 캐시. 표준 순서는 read 시점에 lookup.
        self._latest_joints = dict(zip(msg.name, msg.position))

    def _on_tcp_pose(self, msg: PoseStamped) -> None:
        pos = msg.pose.position
        ori = msg.pose.orientation
        roll, pitch, yaw = quat_to_rpy_deg(ori.x, ori.y, ori.z, ori.w)
        # m → mm 변환. RPY는 deg.
        self._latest_pose_mm_deg = (
            pos.x * 1000.0, pos.y * 1000.0, pos.z * 1000.0,
            roll, pitch, yaw,
        )

    def _on_motion_state(self, msg: String) -> None:
        new_state = msg.data
        if new_state == self._motion_state:
            return
        prev = self._motion_state
        self._motion_state = new_state
        for cb in self.on_motion_change:
            try:
                cb(prev, new_state)
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"on_motion_change callback failed: {exc}")

    def _on_safety_mode(self, msg: SafetyMode) -> None:
        new_mode = int(msg.mode)
        if new_mode == self._safety_mode_id:
            return
        prev_id = self._safety_mode_id
        self._safety_mode_id = new_mode
        for cb in self.on_safety_change:
            try:
                cb(prev_id, new_mode)
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"on_safety_change callback failed: {exc}")
