"""안전 레이어. 실로봇으로 보내기 전 마지막 sanity check.

현재 검사:
  1. Workspace box (target pose의 position이 사전 정의 박스 안)
  2. Trajectory joint delta (단일 관절 누적 이동 max_joint_delta_rad 초과 시 거부)

(2)는 plan만 한 trajectory가 있을 때만 동작. 본 패키지는 현재
plan_only=True에서 trajectory를 받아오는 흐름이 분리되어 있지 않으므로
target pose pre-check (1)만 실행 시점에 사용. (2)는 향후 plan→validate→execute
분리 시 활용.

워크스페이스 박스 정의는 ext_control_params.yaml의 workspace_*_min/max.
"""

from dataclasses import dataclass
from typing import Optional, Tuple

from geometry_msgs.msg import Pose
from moveit_msgs.msg import RobotTrajectory


@dataclass
class WorkspaceBox:
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float

    def contains(self, x: float, y: float, z: float) -> bool:
        return (
            self.x_min <= x <= self.x_max
            and self.y_min <= y <= self.y_max
            and self.z_min <= z <= self.z_max
        )

    def describe(self) -> str:
        return (
            f"x∈[{self.x_min},{self.x_max}] "
            f"y∈[{self.y_min},{self.y_max}] "
            f"z∈[{self.z_min},{self.z_max}]"
        )


def check_target_in_workspace(
    pose: Pose, box: WorkspaceBox
) -> Tuple[bool, str]:
    p = pose.position
    if box.contains(p.x, p.y, p.z):
        return True, "OK"
    return False, (
        f"target ({p.x:.3f}, {p.y:.3f}, {p.z:.3f}) m "
        f"outside workspace {box.describe()}"
    )


def check_trajectory_joint_delta(
    trajectory: Optional[RobotTrajectory], max_delta_rad: float
) -> Tuple[bool, str]:
    """trajectory가 어떤 한 관절에서도 누적 |Δq| > max_delta_rad이면 거부.

    "330° 돌아가는" wraparound 케이스를 잡기 위함. RobotTrajectory.joint_trajectory
    에서 점들 간 차이의 절대값 누적을 사용.
    """
    if trajectory is None or not trajectory.joint_trajectory.points:
        return True, "OK (empty trajectory)"

    pts = trajectory.joint_trajectory.points
    if len(pts) < 2:
        return True, "OK (single point)"

    n_joints = len(pts[0].positions)
    cumulative = [0.0] * n_joints
    for i in range(1, len(pts)):
        for j in range(n_joints):
            cumulative[j] += abs(pts[i].positions[j] - pts[i - 1].positions[j])

    for j, total in enumerate(cumulative):
        if total > max_delta_rad:
            joint_name = (
                trajectory.joint_trajectory.joint_names[j]
                if j < len(trajectory.joint_trajectory.joint_names)
                else f"joint_{j}"
            )
            return False, (
                f"{joint_name} 누적 이동 {total:.2f} rad "
                f"> {max_delta_rad:.2f} rad (wraparound 의심)"
            )

    return True, "OK"
