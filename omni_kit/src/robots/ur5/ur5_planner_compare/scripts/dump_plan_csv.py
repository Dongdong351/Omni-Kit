#!/usr/bin/env python3
"""RViz에서 Plan한 궤적을 CSV로 덤프 — execute 없이 관절값을 PlotJuggler로 보기 위함.

원리:
  RViz MotionPlanning 의 `Plan` 버튼을 누르면 move_group이 plan 결과를
  /display_planned_path (moveit_msgs/DisplayTrajectory) 토픽에 1회 publish한다.
  execute 를 안 해도 이 토픽은 나온다. 이 노드가 그걸 받아 CSV로 떨군다.

사용:
  # host 터미널 (ros2_ws 환경)
  source /opt/ros/humble/setup.bash
  python3 dump_plan_csv.py

  → "waiting ..." 출력되면 RViz 에서 Plan 버튼을 누른다 (execute 불필요).
  → /tmp/plan_traj_001.csv, _002.csv ... 가 plan 할 때마다 쌓인다.

PlotJuggler 로 보기:
  PlotJuggler → Data → "Load Data" → /tmp/plan_traj_001.csv 선택
  → X axis: "time_from_start" 컬럼 지정
  → joint 6개 컬럼을 plot 으로 드래그
  PTP CSV / LIN CSV 를 각각 로드하면 두 궤적을 한 화면에서 비교 가능.

CSV 컬럼:
  time_from_start, <joint_name>_pos, <joint_name>_vel  (joint 순서는 trajectory 기준)
"""

import csv
import os

import rclpy
from rclpy.node import Node

from moveit_msgs.msg import DisplayTrajectory


OUT_DIR = "/tmp"
PREFIX = "plan_traj_"


class PlanCsvDumper(Node):
    def __init__(self):
        super().__init__("plan_csv_dumper")
        # /display_planned_path 는 RViz 도 구독하는 일반 토픽 — QoS 기본으로 충분
        self.sub = self.create_subscription(
            DisplayTrajectory, "/display_planned_path", self.on_traj, 10
        )
        self.count = self._existing_count()
        self.get_logger().info(
            "waiting for /display_planned_path ... "
            "(RViz 에서 Plan 버튼을 누르세요 — execute 안 해도 됨)"
        )

    def _existing_count(self):
        # 이미 있는 plan_traj_*.csv 개수를 세서 이어붙임
        n = 0
        for f in os.listdir(OUT_DIR):
            if f.startswith(PREFIX) and f.endswith(".csv"):
                n += 1
        return n

    def on_traj(self, msg: DisplayTrajectory):
        if not msg.trajectory:
            self.get_logger().warn("DisplayTrajectory 가 비어있음 — skip")
            return

        jt = msg.trajectory[0].joint_trajectory
        if not jt.points:
            self.get_logger().warn("joint_trajectory.points 가 비어있음 — skip")
            return

        self.count += 1
        fname = os.path.join(OUT_DIR, f"{PREFIX}{self.count:03d}.csv")

        names = list(jt.joint_names)
        header = ["time_from_start"]
        header += [f"{n}_pos" for n in names]
        header += [f"{n}_vel" for n in names]

        with open(fname, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for pt in jt.points:
                t = pt.time_from_start.sec + pt.time_from_start.nanosec * 1e-9
                row = [t]
                row += list(pt.positions)
                # velocity 는 일부 planner 에서 비어있을 수 있음 → 길이 보정
                vels = list(pt.velocities) if pt.velocities else [0.0] * len(names)
                row += vels
                w.writerow(row)

        self.get_logger().info(
            f"saved {fname}  —  {len(jt.points)} points, "
            f"duration={t:.3f}s, joints={names}"
        )


def main():
    rclpy.init()
    node = PlanCsvDumper()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
