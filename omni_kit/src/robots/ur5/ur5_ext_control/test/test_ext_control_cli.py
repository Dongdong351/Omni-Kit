"""ext_control_node 통합 테스트 CLI.

사용 (URsim 또는 실로봇 + bringup.launch.py 가동 상태):
  python3 test_ext_control_cli.py --scenario base_ptp_dry
  python3 test_ext_control_cli.py --scenario base_ptp_exec
  python3 test_ext_control_cli.py --scenario tool_lin_exec
  python3 test_ext_control_cli.py --scenario unsafe_workspace
  python3 test_ext_control_cli.py --scenario all

ros2 action send_goal로 직접 호출도 가능. 본 스크립트는 시나리오 일괄 실행용.
"""

import argparse
import sys
import time
from typing import Callable, Dict

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node

from voice_robot_interfaces.action import MoveToPose


class CLIClient(Node):
    def __init__(self) -> None:
        super().__init__("ext_control_cli")
        self._client = ActionClient(self, MoveToPose, "/ur5/move_to_pose")
        self.get_logger().info("waiting for /ur5/move_to_pose ...")
        if not self._client.wait_for_server(timeout_sec=10.0):
            raise RuntimeError("/ur5/move_to_pose 서버 미발견")
        self.get_logger().info("server ready")

    def send(self, goal: MoveToPose.Goal, label: str) -> bool:
        self.get_logger().info(
            f"=== {label} === frame={goal.reference_frame} motion={goal.motion_type} "
            f"dry_run={goal.dry_run} pos_mm=({goal.position_mm.x},{goal.position_mm.y},"
            f"{goal.position_mm.z}) rpy_deg=({goal.orientation_rpy_deg.x},"
            f"{goal.orientation_rpy_deg.y},{goal.orientation_rpy_deg.z})"
        )

        send_future = self._client.send_goal_async(goal, feedback_callback=self._on_feedback)
        rclpy.spin_until_future_complete(self, send_future, timeout_sec=10.0)
        handle = send_future.result()
        if handle is None or not handle.accepted:
            self.get_logger().error(f"[{label}] goal rejected")
            return False

        result_future = handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future, timeout_sec=60.0)
        wrapper = result_future.result()
        if wrapper is None:
            self.get_logger().error(f"[{label}] no result")
            return False

        result = wrapper.result
        self.get_logger().info(
            f"[{label}] success={result.success} message={result.message!r} "
            f"plan={result.planning_time_sec:.3f}s exec={result.execution_time_sec:.3f}s"
        )
        return bool(result.success)

    def _on_feedback(self, fb_msg) -> None:
        fb = fb_msg.feedback
        self.get_logger().info(f"  feedback phase={fb.phase} progress={fb.progress:.2f}")


# ── Goal builders ──────────────────────────────────────────────────────


def _make_goal(
    frame: str,
    motion: str,
    pos_mm,
    rpy_deg,
    *,
    vel: float = 0.1,
    acc: float = 0.1,
    dry_run: bool = False,
) -> MoveToPose.Goal:
    g = MoveToPose.Goal()
    g.reference_frame = frame
    g.motion_type = motion
    g.position_mm.x, g.position_mm.y, g.position_mm.z = pos_mm
    g.orientation_rpy_deg.x, g.orientation_rpy_deg.y, g.orientation_rpy_deg.z = rpy_deg
    g.vel_scale = vel
    g.acc_scale = acc
    g.dry_run = dry_run
    return g


# ── Scenarios ──────────────────────────────────────────────────────────
# 좌표는 UR5의 일반적 home 자세 부근 (base_link 기준).


def base_ptp_dry(c: CLIClient) -> bool:
    g = _make_goal("base", "PTP", (400, 0, 300), (180, 0, 0), dry_run=True)
    return c.send(g, "base_ptp_dry")


def base_ptp_exec(c: CLIClient) -> bool:
    g = _make_goal("base", "PTP", (400, 0, 300), (180, 0, 0), dry_run=False)
    return c.send(g, "base_ptp_exec")


def base_lin_exec(c: CLIClient) -> bool:
    g = _make_goal("base", "LIN", (400, 100, 300), (180, 0, 0), dry_run=False)
    return c.send(g, "base_lin_exec")


def tool_lin_exec(c: CLIClient) -> bool:
    # 현재 TCP에서 +Z 방향 5cm
    g = _make_goal("tool", "LIN", (0, 0, 50), (0, 0, 0), dry_run=False)
    return c.send(g, "tool_lin_exec")


def unsafe_workspace(c: CLIClient) -> bool:
    """워크스페이스 박스 밖 좌표 → safety가 거부해야 함 (success=False 기대)."""
    g = _make_goal("base", "PTP", (0, 0, 2000), (0, 0, 0), dry_run=True)
    ok = c.send(g, "unsafe_workspace")
    # 거부되어야 정상이므로 not ok면 PASS
    return not ok


SCENARIOS: Dict[str, Callable[[CLIClient], bool]] = {
    "base_ptp_dry": base_ptp_dry,
    "base_ptp_exec": base_ptp_exec,
    "base_lin_exec": base_lin_exec,
    "tool_lin_exec": tool_lin_exec,
    "unsafe_workspace": unsafe_workspace,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scenario", choices=list(SCENARIOS.keys()) + ["all"], default="base_ptp_dry"
    )
    args = parser.parse_args()

    rclpy.init()
    try:
        client = CLIClient()
    except RuntimeError as e:
        print(f"FATAL: {e}", file=sys.stderr)
        rclpy.shutdown()
        return 2

    if args.scenario == "all":
        order = ["base_ptp_dry", "unsafe_workspace", "base_ptp_exec", "base_lin_exec", "tool_lin_exec"]
        results = {}
        for name in order:
            results[name] = SCENARIOS[name](client)
            time.sleep(1.0)
        print("\n=== summary ===")
        for name, ok in results.items():
            print(f"  {name}: {'PASS' if ok else 'FAIL'}")
        rc = 0 if all(results.values()) else 1
    else:
        ok = SCENARIOS[args.scenario](client)
        print(f"{args.scenario}: {'PASS' if ok else 'FAIL'}")
        rc = 0 if ok else 1

    client.destroy_node()
    rclpy.shutdown()
    return rc


if __name__ == "__main__":
    sys.exit(main())
