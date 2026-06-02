#!/usr/bin/env python3
"""Pilz PTP vs OMPL 경로 비교 시각화 노드.

같은 motion request를 OMPL N회, Pilz PTP 1회 plan하고
각 trajectory의 TCP(tool0) 궤적을 RViz MarkerArray로 publish한다.

PPT 발표용 메시지:
  - OMPL은 같은 요청에도 매번 다른 경로 (RRT 비결정)
  - Pilz PTP는 같은 요청에 항상 동일한 joint-space 보간 (결정적)

서비스 의존:
  - /plan_kinematic_path (moveit_msgs/GetMotionPlan)
  - /compute_fk         (moveit_msgs/GetPositionFK)

publish:
  - /planner_compare/markers (visualization_msgs/MarkerArray)
      ns=ompl       : 빨간 LINE_STRIP × N (alpha=0.5)
      ns=pilz_ptp   : 초록 LINE_STRIP × 1 (alpha=1.0, 두꺼움)
      ns=endpoints  : 흰 SPHERE × 2 (start / target)
"""

import math

import rclpy
from rclpy.duration import Duration
from rclpy.node import Node

from geometry_msgs.msg import Point
from moveit_msgs.msg import (
    Constraints,
    JointConstraint,
    MotionPlanRequest,
    RobotState,
)
from moveit_msgs.srv import GetMotionPlan, GetPositionFK
from sensor_msgs.msg import JointState
from std_msgs.msg import ColorRGBA, Header
from visualization_msgs.msg import Marker, MarkerArray


GROUP = "ur_manipulator"
TIP_LINK = "tool0"
BASE_FRAME = "base_link"

JOINT_NAMES = [
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint",
]

# Home 비슷한 시작 자세 (UR5 일반 ready pose)
START_JOINTS = [
    0.0,
    -math.pi / 2,
    0.0,
    -math.pi / 2,
    0.0,
    0.0,
]

# Target — base를 90° 회전 + elbow 펼침
# OMPL은 시작↔끝 사이를 시계/반시계, 위/아래 등 다양한 경로로 풀어냄
TARGET_JOINTS = [
    math.pi / 2,
    -math.pi / 2,
    math.pi / 2,
    -math.pi / 2,
    0.0,
    0.0,
]


class PlannerCompareNode(Node):
    def __init__(self):
        super().__init__("planner_compare_node")

        self.declare_parameter("ompl_attempts", 5)
        self.declare_parameter("loop_period_sec", 8.0)
        self.declare_parameter("allowed_planning_time", 5.0)

        self.ompl_attempts = (
            self.get_parameter("ompl_attempts").get_parameter_value().integer_value
        )
        self.allowed_planning_time = (
            self.get_parameter("allowed_planning_time")
            .get_parameter_value()
            .double_value
        )
        loop_period = (
            self.get_parameter("loop_period_sec").get_parameter_value().double_value
        )

        self.plan_client = self.create_client(GetMotionPlan, "/plan_kinematic_path")
        self.fk_client = self.create_client(GetPositionFK, "/compute_fk")
        self.marker_pub = self.create_publisher(
            MarkerArray, "/planner_compare/markers", 10
        )

        self.get_logger().info("waiting for /plan_kinematic_path ...")
        if not self.plan_client.wait_for_service(timeout_sec=60.0):
            self.get_logger().error("plan service not available — abort")
            raise RuntimeError("plan service timeout")

        self.get_logger().info("waiting for /compute_fk ...")
        if not self.fk_client.wait_for_service(timeout_sec=60.0):
            self.get_logger().error("fk service not available — abort")
            raise RuntimeError("fk service timeout")

        self.get_logger().info(
            f"setup OK — ompl_attempts={self.ompl_attempts}, "
            f"loop={loop_period}s, planning_time={self.allowed_planning_time}s"
        )

        # 즉시 1회 실행 + 이후 주기적으로 갱신
        self.timer = self.create_timer(loop_period, self.run_compare)
        self.run_compare()

    # ──────────────────────────────────────────────────────────────────
    def make_plan_request(self, pipeline: str, planner: str) -> GetMotionPlan.Request:
        req = GetMotionPlan.Request()
        mp: MotionPlanRequest = req.motion_plan_request
        mp.pipeline_id = pipeline
        if planner:
            mp.planner_id = planner
        mp.group_name = GROUP
        mp.num_planning_attempts = 1
        mp.allowed_planning_time = self.allowed_planning_time
        mp.max_velocity_scaling_factor = 0.1
        mp.max_acceleration_scaling_factor = 0.1

        js = JointState()
        js.name = list(JOINT_NAMES)
        js.position = list(START_JOINTS)
        start = RobotState()
        start.joint_state = js
        start.is_diff = False
        mp.start_state = start

        c = Constraints()
        c.name = "goal"
        for jname, jpos in zip(JOINT_NAMES, TARGET_JOINTS):
            jc = JointConstraint()
            jc.joint_name = jname
            jc.position = float(jpos)
            jc.tolerance_above = 1e-3
            jc.tolerance_below = 1e-3
            jc.weight = 1.0
            c.joint_constraints.append(jc)
        mp.goal_constraints.append(c)
        return req

    def call_plan(self, pipeline: str, planner: str):
        req = self.make_plan_request(pipeline, planner)
        future = self.plan_client.call_async(req)
        rclpy.spin_until_future_complete(self, future, timeout_sec=15.0)
        if not future.done():
            self.get_logger().warn(f"{pipeline}/{planner}: timeout")
            return None
        resp = future.result()
        if resp is None or resp.motion_plan_response.error_code.val != 1:
            code = (
                resp.motion_plan_response.error_code.val if resp is not None else "?"
            )
            self.get_logger().warn(f"{pipeline}/{planner}: plan failed (code={code})")
            return None
        return resp.motion_plan_response.trajectory.joint_trajectory

    def fk_point(self, joint_positions):
        req = GetPositionFK.Request()
        req.header = Header(frame_id=BASE_FRAME)
        req.fk_link_names = [TIP_LINK]
        js = JointState()
        js.name = list(JOINT_NAMES)
        js.position = [float(p) for p in joint_positions]
        req.robot_state.joint_state = js
        future = self.fk_client.call_async(req)
        rclpy.spin_until_future_complete(self, future, timeout_sec=5.0)
        if not future.done():
            return None
        res = future.result()
        if res is None or not res.pose_stamped:
            return None
        return res.pose_stamped[0].pose.position

    def trajectory_to_cartesian(self, traj):
        out = []
        name_to_idx = {n: i for i, n in enumerate(traj.joint_names)}
        for pt in traj.points:
            ordered = [pt.positions[name_to_idx[n]] for n in JOINT_NAMES]
            p = self.fk_point(ordered)
            if p is not None:
                out.append(Point(x=p.x, y=p.y, z=p.z))
        return out

    # ──────────────────────────────────────────────────────────────────
    def make_line_marker(self, points, color, marker_id, ns, scale):
        m = Marker()
        m.header.frame_id = BASE_FRAME
        m.header.stamp = self.get_clock().now().to_msg()
        m.ns = ns
        m.id = marker_id
        m.type = Marker.LINE_STRIP
        m.action = Marker.ADD
        m.scale.x = scale
        m.color = color
        m.points = points
        m.pose.orientation.w = 1.0
        m.lifetime = Duration(seconds=60).to_msg()
        return m

    def make_sphere_marker(self, point, color, marker_id, ns, scale=0.025):
        m = Marker()
        m.header.frame_id = BASE_FRAME
        m.header.stamp = self.get_clock().now().to_msg()
        m.ns = ns
        m.id = marker_id
        m.type = Marker.SPHERE
        m.action = Marker.ADD
        m.scale.x = m.scale.y = m.scale.z = scale
        m.color = color
        m.pose.position = point
        m.pose.orientation.w = 1.0
        m.lifetime = Duration(seconds=60).to_msg()
        return m

    # ──────────────────────────────────────────────────────────────────
    def run_compare(self):
        self.get_logger().info("=== comparing planners ===")

        # 이전 마커 비우기
        clear = MarkerArray()
        clear_marker = Marker()
        clear_marker.action = Marker.DELETEALL
        clear.markers.append(clear_marker)
        self.marker_pub.publish(clear)

        markers = MarkerArray()
        mid = 0

        red = ColorRGBA(r=1.0, g=0.2, b=0.2, a=0.5)
        green = ColorRGBA(r=0.2, g=1.0, b=0.2, a=1.0)
        white = ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)

        # OMPL × N — RRT는 매번 다른 경로
        for i in range(self.ompl_attempts):
            traj = self.call_plan("ompl", "")
            if traj is None:
                continue
            pts = self.trajectory_to_cartesian(traj)
            self.get_logger().info(f"  ompl #{i}: {len(pts)} pts")
            if pts:
                markers.markers.append(
                    self.make_line_marker(pts, red, mid, "ompl", scale=0.003)
                )
                mid += 1

        # Pilz PTP — joint-space에서 시간 최적 보간, 항상 동일 경로
        traj = self.call_plan("pilz", "PTP")
        if traj is not None:
            pts = self.trajectory_to_cartesian(traj)
            self.get_logger().info(f"  pilz PTP: {len(pts)} pts")
            if pts:
                markers.markers.append(
                    self.make_line_marker(pts, green, mid, "pilz_ptp", scale=0.008)
                )
                mid += 1

        # 시작/끝 점
        start_p = self.fk_point(START_JOINTS)
        target_p = self.fk_point(TARGET_JOINTS)
        if start_p is not None:
            markers.markers.append(
                self.make_sphere_marker(
                    Point(x=start_p.x, y=start_p.y, z=start_p.z),
                    white, mid, "endpoints",
                )
            )
            mid += 1
        if target_p is not None:
            markers.markers.append(
                self.make_sphere_marker(
                    Point(x=target_p.x, y=target_p.y, z=target_p.z),
                    white, mid, "endpoints",
                )
            )
            mid += 1

        self.marker_pub.publish(markers)
        self.get_logger().info(
            f"published {len(markers.markers)} markers — "
            "RViz Add → MarkerArray → /planner_compare/markers"
        )


def main():
    rclpy.init()
    try:
        node = PlannerCompareNode()
    except RuntimeError as e:
        print(f"[planner_compare] init failed: {e}")
        rclpy.shutdown()
        return
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
