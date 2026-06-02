"""Pilz MoveGroup Action 클라이언트.

Pilz는 ROS2 MoveIt2의 표준 `move_action` (moveit_msgs.action.MoveGroup)을 통해 호출됨.
다른 점은 MotionPlanRequest의 두 필드:
  - pipeline_id = "pilz"  (planning_pipelines에 등록된 이름)
  - planner_id  = "PTP" | "LIN" | "CIRC"

실행 흐름 (plan_and_execute):
  1. send_goal_async  → goal accept/reject
  2. get_result_async → 결과 (error_code, trajectory, planning_time)
  3. dry_run 시 planning_options.plan_only=True → execute 단계 생략

ActionServer 안에서 호출되므로 동기 폴링 (time.sleep) 사용.
ActionClient는 ReentrantCallbackGroup에 두어 ActionServer의 MutuallyExclusive 그룹과
스레드 분리 → MultiThreadedExecutor에서 deadlock 없음.
"""

import threading
import time
from dataclasses import dataclass
from typing import List, Optional

import rclpy
from geometry_msgs.msg import Pose
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import (
    BoundingVolume,
    Constraints,
    JointConstraint,
    MotionPlanRequest,
    OrientationConstraint,
    PlanningOptions,
    PositionConstraint,
    RobotTrajectory,
)
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from shape_msgs.msg import SolidPrimitive


# moveit_msgs/MoveItErrorCodes
SUCCESS = 1


@dataclass
class PilzResult:
    success: bool
    message: str
    trajectory: Optional[RobotTrajectory]
    planning_time: float
    execution_time: float


class PilzClient:
    """`/move_action` 위에 PTP/LIN 모션을 얇게 감싼 클라이언트."""

    def __init__(
        self,
        node: Node,
        move_group_name: str,
        planning_link: str,
        base_frame: str,
        joint_names: Optional[List[str]] = None,
        pilz_pipeline_id: str = "pilz",
        position_tolerance_m: float = 0.001,
        orientation_tolerance_rad: float = 0.0175,
        action_name: str = "/move_action",
    ) -> None:
        self._node = node
        self._group = move_group_name
        self._link = planning_link
        self._base = base_frame
        self._joint_names = joint_names or [
            "shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
            "wrist_1_joint", "wrist_2_joint", "wrist_3_joint",
        ]
        self._pipeline = pilz_pipeline_id
        self._pos_tol = position_tolerance_m
        self._ori_tol = orientation_tolerance_rad

        # ActionServer와 별도 스레드에서 콜백 처리되도록 Reentrant 그룹.
        self._cbg = ReentrantCallbackGroup()
        self._client = ActionClient(
            node, MoveGroup, action_name, callback_group=self._cbg
        )

        # 진행 중인 MoveGroup goal handle. cancel_current()에서 참조.
        self._current_handle = None
        self._handle_lock = threading.Lock()
        # cancel future GC 방지용 (ros가 cleanup하기 전 결과 받기 위함)
        self._pending_cancel_future = None

    def wait_for_server(self, timeout_sec: float = 10.0) -> bool:
        return self._client.wait_for_server(timeout_sec=timeout_sec)

    # ── 공개 API ────────────────────────────────────────────────────────

    def plan_and_execute(
        self,
        target_pose: Pose,
        motion_type: str,
        vel_scale: float,
        acc_scale: float,
        dry_run: bool,
        on_feedback=None,
    ) -> PilzResult:
        if motion_type not in ("PTP", "LIN"):
            return PilzResult(False, f"unsupported motion_type: {motion_type}", None, 0.0, 0.0)

        goal = self._build_goal(target_pose, motion_type, vel_scale, acc_scale, dry_run)
        return self._send_and_wait(goal, on_feedback, dry_run)

    def plan_and_execute_joint(
        self,
        target_joints: List[float],
        vel_scale: float,
        acc_scale: float,
        dry_run: bool,
        on_feedback=None,
    ) -> PilzResult:
        """관절 좌표 goal로 PTP. home 복귀 등에 사용."""
        if len(target_joints) != len(self._joint_names):
            return PilzResult(
                False,
                f"joint count mismatch: got {len(target_joints)}, expected {len(self._joint_names)}",
                None, 0.0, 0.0,
            )
        goal = self._build_joint_goal(target_joints, vel_scale, acc_scale, dry_run)
        return self._send_and_wait(goal, on_feedback, dry_run)

    def cancel_current(self) -> bool:
        """진행 중인 MoveGroup goal을 cancel. 호출 후 plan_and_execute 측은 result에서
        cancel 상태를 받게 됨. cancel 가능한 goal이 없으면 False 반환.

        cancel 응답 로그 출력 — MoveGroup이 cancel 거부 시 디버깅 단서."""
        with self._handle_lock:
            h = self._current_handle
        if h is None or not h.accepted:
            self._node.get_logger().warn(
                f"cancel_current: no active handle "
                f"(handle={'None' if h is None else 'not accepted'})"
            )
            return False

        self._node.get_logger().warn("cancel_current: sending cancel_goal_async")
        fut = h.cancel_goal_async()
        # GC 방지 + 응답 로깅
        self._pending_cancel_future = fut
        fut.add_done_callback(self._on_cancel_response)
        return True

    def _on_cancel_response(self, future) -> None:
        try:
            resp = future.result()
        except Exception as e:
            self._node.get_logger().error(f"cancel response 예외: {e}")
            return
        # CancelGoal.Response: return_code (0=NONE, 1=REJECTED, 2=UNKNOWN_GOAL_ID,
        # 3=GOAL_TERMINATED), goals_canceling: 실제 cancel 진행 중인 goal 리스트
        n = len(getattr(resp, "goals_canceling", []) or [])
        self._node.get_logger().warn(
            f"cancel response: return_code={resp.return_code}, "
            f"goals_canceling={n}"
        )

    # ── 내부: 공통 송출/대기 ───────────────────────────────────────────

    def _send_and_wait(self, goal, on_feedback, dry_run: bool) -> PilzResult:
        # 1) goal 송출
        send_future = self._client.send_goal_async(goal, feedback_callback=on_feedback)
        if not self._wait_future(send_future, timeout_sec=10.0):
            return PilzResult(False, "send_goal_async timeout", None, 0.0, 0.0)
        handle = send_future.result()
        if handle is None or not handle.accepted:
            return PilzResult(False, "move_group이 goal을 거절", None, 0.0, 0.0)

        # 2) 진행 중 핸들 보관 (cancel_current에서 사용)
        with self._handle_lock:
            self._current_handle = handle

        try:
            t0 = time.monotonic()
            result_future = handle.get_result_async()
            if not self._wait_future(result_future, timeout_sec=30.0):
                return PilzResult(False, "result timeout (30s 초과)", None, 0.0, 0.0)
            wrapper = result_future.result()
            execution_time = time.monotonic() - t0

            if wrapper is None:
                return PilzResult(False, "result wrapper None", None, 0.0, 0.0)

            result = wrapper.result
            ec = result.error_code.val
            if ec != SUCCESS:
                return PilzResult(
                    False,
                    f"MoveGroup error_code={ec} ({_error_code_name(ec)})",
                    None,
                    float(result.planning_time),
                    execution_time,
                )

            traj = result.planned_trajectory if dry_run else result.executed_trajectory
            if traj is None or not traj.joint_trajectory.points:
                traj = result.planned_trajectory

            return PilzResult(True, "OK", traj, float(result.planning_time), execution_time)
        finally:
            with self._handle_lock:
                self._current_handle = None

    # ── 내부 헬퍼 ───────────────────────────────────────────────────────

    def _build_goal(
        self,
        target_pose: Pose,
        motion_type: str,
        vel_scale: float,
        acc_scale: float,
        dry_run: bool,
    ) -> MoveGroup.Goal:
        req = MotionPlanRequest()
        req.group_name = self._group
        req.pipeline_id = self._pipeline
        req.planner_id = motion_type
        req.num_planning_attempts = 1
        req.allowed_planning_time = 5.0
        req.max_velocity_scaling_factor = float(vel_scale)
        req.max_acceleration_scaling_factor = float(acc_scale)
        req.goal_constraints = [self._pose_to_constraints(target_pose)]

        opts = PlanningOptions()
        opts.plan_only = bool(dry_run)
        opts.look_around = False
        opts.replan = False

        goal = MoveGroup.Goal()
        goal.request = req
        goal.planning_options = opts
        return goal

    def _build_joint_goal(
        self,
        target_joints: List[float],
        vel_scale: float,
        acc_scale: float,
        dry_run: bool,
    ) -> MoveGroup.Goal:
        """관절 좌표 goal. home 복귀 등 결정적 자세 이동에 사용. 항상 PTP."""
        req = MotionPlanRequest()
        req.group_name = self._group
        req.pipeline_id = self._pipeline
        req.planner_id = "PTP"  # joint goal은 항상 PTP
        req.num_planning_attempts = 1
        req.allowed_planning_time = 5.0
        req.max_velocity_scaling_factor = float(vel_scale)
        req.max_acceleration_scaling_factor = float(acc_scale)

        c = Constraints()
        c.name = "joint_goal"
        for name, q in zip(self._joint_names, target_joints):
            jc = JointConstraint()
            jc.joint_name = name
            jc.position = float(q)
            jc.tolerance_above = 0.01
            jc.tolerance_below = 0.01
            jc.weight = 1.0
            c.joint_constraints.append(jc)
        req.goal_constraints = [c]

        opts = PlanningOptions()
        opts.plan_only = bool(dry_run)
        opts.look_around = False
        opts.replan = False

        goal = MoveGroup.Goal()
        goal.request = req
        goal.planning_options = opts
        return goal

    def _pose_to_constraints(self, target_pose: Pose) -> Constraints:
        c = Constraints()
        c.name = "move_to_pose"

        pc = PositionConstraint()
        pc.header.frame_id = self._base
        pc.link_name = self._link
        sphere = SolidPrimitive()
        sphere.type = SolidPrimitive.SPHERE
        sphere.dimensions = [float(self._pos_tol)]
        bv = BoundingVolume()
        bv.primitives.append(sphere)
        # constraint region의 sphere 중심은 target position. orientation은 무관.
        anchor = Pose()
        anchor.position = target_pose.position
        anchor.orientation.w = 1.0
        bv.primitive_poses.append(anchor)
        pc.constraint_region = bv
        pc.weight = 1.0
        c.position_constraints.append(pc)

        oc = OrientationConstraint()
        oc.header.frame_id = self._base
        oc.link_name = self._link
        oc.orientation = target_pose.orientation
        oc.absolute_x_axis_tolerance = float(self._ori_tol)
        oc.absolute_y_axis_tolerance = float(self._ori_tol)
        oc.absolute_z_axis_tolerance = float(self._ori_tol)
        oc.weight = 1.0
        c.orientation_constraints.append(oc)

        return c

    def _wait_future(self, future, timeout_sec: float, poll_sec: float = 0.05) -> bool:
        deadline = time.monotonic() + timeout_sec
        while not future.done():
            if not rclpy.ok():
                return False
            if time.monotonic() > deadline:
                return False
            time.sleep(poll_sec)
        return True


def _error_code_name(val: int) -> str:
    # moveit_msgs/MoveItErrorCodes 자주 만나는 코드
    names = {
        1: "SUCCESS",
        99999: "FAILURE",
        -1: "PLANNING_FAILED",
        -2: "INVALID_MOTION_PLAN",
        -3: "MOTION_PLAN_INVALIDATED_BY_ENVIRONMENT_CHANGE",
        -4: "CONTROL_FAILED",  # estop 후 controller deactivate 시 흔히 발생
        -5: "UNABLE_TO_AQUIRE_SENSOR_DATA",
        -6: "TIMED_OUT",
        -7: "PREEMPTED",
        -10: "START_STATE_IN_COLLISION",
        -12: "GOAL_IN_COLLISION",
        -13: "GOAL_VIOLATES_PATH_CONSTRAINTS",
        -14: "GOAL_CONSTRAINTS_VIOLATED",
        -15: "INVALID_GROUP_NAME",
        -16: "INVALID_GOAL_CONSTRAINTS",
        -17: "INVALID_ROBOT_STATE",
        -18: "INVALID_LINK_NAME",
        -19: "INVALID_OBJECT_NAME",
        -21: "FRAME_TRANSFORM_FAILURE",
    }
    return names.get(val, f"code_{val}")
