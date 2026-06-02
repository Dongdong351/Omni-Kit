"""MoveIt2 카르테시안 경로 클라이언트.

MoveGroup 노드의 두 서비스를 사용:
  /compute_fk                — joint config → TCP pose
  /compute_cartesian_path    — 시작 joint + 카르테시안 waypoint pose → joint trajectory

waypoint_mover에서:
  1. 슬롯의 joint config로 FK → 그 슬롯의 TCP pose 얻음
  2. approach pose = pose + z_offset (base frame z+)
  3. compute_cartesian_path([approach_pose, slot_pose])로 직선 trajectory 받음
  4. trajectory의 time을 원하는 cartesian velocity에 맞춰 재스케일 (rescale_trajectory_to_total)
  5. FollowJointTrajectory action에 송출
"""

import math
from copy import deepcopy
from typing import List, Optional, Tuple

from rclpy.node import Node

from geometry_msgs.msg import Pose
from sensor_msgs.msg import JointState
from moveit_msgs.msg import RobotState, RobotTrajectory
from moveit_msgs.srv import GetCartesianPath, GetPositionFK, GetPositionIK
from trajectory_msgs.msg import JointTrajectory


GROUP_NAME    = "ur_manipulator"   # ur_moveit_config의 SRDF group
TIP_LINK      = "tool0"            # UR end-effector link (TCP offset 미적용)
BASE_FRAME    = "base_link"


class CartesianMotionClient:
    """MoveIt2 GetCartesianPath / GetPositionFK 서비스 래퍼.

    waypoint_mover에서 self._cart = CartesianMotionClient(self) 로 사용.
    """

    def __init__(self, node: Node, joint_names: List[str],
                 fk_service: str = "/compute_fk",
                 ik_service: str = "/compute_ik",
                 cartesian_service: str = "/compute_cartesian_path"):
        self._node = node
        self._joint_names = joint_names
        self._fk_cli = node.create_client(GetPositionFK, fk_service)
        self._ik_cli = node.create_client(GetPositionIK, ik_service)
        self._cart_cli = node.create_client(GetCartesianPath, cartesian_service)

    def wait_for_services(self, timeout_sec: float = 10.0) -> bool:
        ok = (
            self._fk_cli.wait_for_service(timeout_sec=timeout_sec)
            and self._ik_cli.wait_for_service(timeout_sec=timeout_sec)
            and self._cart_cli.wait_for_service(timeout_sec=timeout_sec)
        )
        if not ok:
            self._node.get_logger().error(
                "MoveIt2 services not available. "
                "ur_moveit.launch.py 가 떠 있는지 확인."
            )
        return ok

    # ── FK: joint → pose ────────────────────────────────────────────────
    def get_fk(self, joint_positions: List[float],
               link_name: str = TIP_LINK,
               frame_id: str = BASE_FRAME) -> Optional[Pose]:
        req = GetPositionFK.Request()
        req.header.frame_id = frame_id
        req.fk_link_names = [link_name]
        req.robot_state = self._make_robot_state(joint_positions)

        future = self._fk_cli.call_async(req)
        # rclpy spin은 호출자가 책임 (waypoint_mover에서 spin_until_future_complete)
        import rclpy
        rclpy.spin_until_future_complete(self._node, future)
        resp = future.result()
        if resp is None or not resp.pose_stamped:
            self._node.get_logger().error("FK 응답 없음")
            return None
        if resp.error_code.val != resp.error_code.SUCCESS:
            self._node.get_logger().error(f"FK 실패: error={resp.error_code.val}")
            return None
        return resp.pose_stamped[0].pose

    # ── IK: pose → joint (seed 근처 해) ────────────────────────────────
    def get_ik(self, target_pose: Pose,
               seed_joint: List[float],
               link_name: str = TIP_LINK,
               group_name: str = GROUP_NAME,
               frame_id: str = BASE_FRAME,
               timeout_sec: float = 0.5) -> Optional[List[float]]:
        """target_pose의 IK를 seed_joint 근처에서 풀이. 반환은 JOINT_NAMES 순서."""
        from builtin_interfaces.msg import Duration as DurationMsg
        from geometry_msgs.msg import PoseStamped

        req = GetPositionIK.Request()
        req.ik_request.group_name = group_name
        req.ik_request.robot_state = self._make_robot_state(seed_joint)
        req.ik_request.avoid_collisions = False
        req.ik_request.ik_link_name = link_name
        req.ik_request.pose_stamped = PoseStamped()
        req.ik_request.pose_stamped.header.frame_id = frame_id
        req.ik_request.pose_stamped.pose = target_pose
        req.ik_request.timeout = DurationMsg(
            sec=int(timeout_sec), nanosec=int((timeout_sec % 1) * 1e9)
        )

        future = self._ik_cli.call_async(req)
        import rclpy
        rclpy.spin_until_future_complete(self._node, future)
        resp = future.result()
        if resp is None:
            self._node.get_logger().error("IK 응답 없음")
            return None
        if resp.error_code.val != resp.error_code.SUCCESS:
            self._node.get_logger().error(f"IK 실패: error={resp.error_code.val}")
            return None

        # 응답 joint state에서 우리 JOINT_NAMES 순서로 추출
        sol = dict(zip(resp.solution.joint_state.name, resp.solution.joint_state.position))
        try:
            return [sol[name] for name in self._joint_names]
        except KeyError:
            self._node.get_logger().error(
                f"IK 응답에 일부 joint 누락: {resp.solution.joint_state.name}"
            )
            return None

    # ── compute_cartesian_path ──────────────────────────────────────────
    def compute_path(self,
                     start_joint: List[float],
                     waypoints: List[Pose],
                     max_step: float = 0.005,
                     jump_threshold: float = 0.0,
                     avoid_collisions: bool = True,
                     link_name: str = TIP_LINK,
                     group_name: str = GROUP_NAME,
                     frame_id: str = BASE_FRAME
                     ) -> Tuple[Optional[RobotTrajectory], float]:
        """카르테시안 직선 경로의 joint trajectory 계산.

        Returns:
          (trajectory, fraction). fraction이 1.0이면 끝까지 풀이 성공.
          fraction < 1.0이면 일부만 풀린 trajectory (사용 권장 안 함).
        """
        req = GetCartesianPath.Request()
        req.header.frame_id = frame_id
        req.start_state = self._make_robot_state(start_joint)
        req.group_name = group_name
        req.link_name = link_name
        req.waypoints = waypoints
        req.max_step = max_step
        req.jump_threshold = jump_threshold
        req.avoid_collisions = avoid_collisions

        future = self._cart_cli.call_async(req)
        import rclpy
        rclpy.spin_until_future_complete(self._node, future)
        resp = future.result()
        if resp is None:
            self._node.get_logger().error("compute_cartesian_path 응답 없음")
            return None, 0.0

        if resp.error_code.val != resp.error_code.SUCCESS:
            self._node.get_logger().error(
                f"compute_cartesian_path 실패: error={resp.error_code.val}"
            )
            return None, float(resp.fraction)

        return resp.solution, float(resp.fraction)

    # ── 헬퍼 ────────────────────────────────────────────────────────────
    def _make_robot_state(self, joint_positions: List[float]) -> RobotState:
        rs = RobotState()
        rs.joint_state = JointState()
        rs.joint_state.name = list(self._joint_names)
        rs.joint_state.position = list(joint_positions)
        return rs


def pose_with_z_offset(pose: Pose, dz_m: float) -> Pose:
    """주어진 pose의 z만 dz_m만큼 더한 새 pose 반환 (base frame 기준)."""
    out = deepcopy(pose)
    out.position.z += dz_m
    return out


def pose_distance(p1: Pose, p2: Pose) -> float:
    dx = p1.position.x - p2.position.x
    dy = p1.position.y - p2.position.y
    dz = p1.position.z - p2.position.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def rescale_trajectory_to_total(joint_traj: JointTrajectory,
                                target_total_sec: float,
                                min_total_sec: float = 0.5,
                                profile: str = "quintic") -> None:
    """trajectory의 마지막 time_from_start가 target_total_sec이 되도록 모든 point의
    시간을 재분배.

    profile:
      "linear"  — 비례 스케일. 가속/감속 없음.
      "quintic" — quintic smoothstep 분배. 시작/끝에서 속도 0, 부드러운 가속/감속.
                  s(τ) = 10τ³ − 15τ⁴ + 6τ⁵   (τ는 정규화 시간 0~1)

    velocity / acceleration 필드는 비워서 컨트롤러가 스플라인 보간으로 처리하게 둔다.
    """
    if not joint_traj.points:
        return
    target = max(target_total_sec, min_total_sec)
    n = len(joint_traj.points)

    if profile == "quintic":
        for i, pt in enumerate(joint_traj.points):
            tau = i / max(n - 1, 1)
            s = 10.0 * tau ** 3 - 15.0 * tau ** 4 + 6.0 * tau ** 5
            t = target * s
            pt.time_from_start.sec = int(t)
            pt.time_from_start.nanosec = int((t - int(t)) * 1e9)
            pt.velocities = []
            pt.accelerations = []
        return

    # profile == "linear" — 기존 비례 스케일
    last = joint_traj.points[-1].time_from_start
    last_sec = last.sec + last.nanosec * 1e-9

    if last_sec <= 1e-6:
        for i, pt in enumerate(joint_traj.points):
            t = (i + 1) / n * target
            pt.time_from_start.sec = int(t)
            pt.time_from_start.nanosec = int((t - int(t)) * 1e9)
            pt.velocities = []
            pt.accelerations = []
        return

    scale = target / last_sec
    inv_scale = 1.0 / scale
    inv_scale_sq = inv_scale * inv_scale

    for pt in joint_traj.points:
        t_sec = (pt.time_from_start.sec + pt.time_from_start.nanosec * 1e-9) * scale
        pt.time_from_start.sec = int(t_sec)
        pt.time_from_start.nanosec = int((t_sec - int(t_sec)) * 1e9)
        if pt.velocities:
            pt.velocities = [v * inv_scale for v in pt.velocities]
        if pt.accelerations:
            pt.accelerations = [a * inv_scale_sq for a in pt.accelerations]
