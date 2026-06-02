"""Abstract interfaces for robot arm and gripper drivers.

These ABCs define the contract that every concrete driver in
``robots/<name>/<name>_arm_driver/`` and ``robots/<name>/<name>_gripper_driver/``
must satisfy. The voice/LLM/scenario layers call these methods through a thin
ROS2 srv handler, so signatures map 1:1 to ``voice_robot_interfaces`` (§8).

Units (REP-103 SI; PROJECT_BRIEF §8 unit policy):
- All linear quantities: meters
- All angular quantities: radians
- Forces: newtons
- Velocities: m/s, rad/s
- vel_scale / acc_scale: dimensionless 0.0-1.0

Note: voice_robot_interfaces srv/msg use mm/deg for human/LLM
friendliness. Conversion happens in srv handlers, NOT in this ABC
or any concrete driver. ABC and drivers are SI-only.

ROS-agnostic on purpose: no rclpy / rosidl types here so the ABCs can be
unit-tested without a ROS context.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class Pose:
    """TCP pose in the robot base frame.

    Mirrors ``geometry_msgs/Pose`` without the ROS dependency.
    """

    position: tuple[float, float, float]            # (x, y, z) meters
    orientation: tuple[float, float, float, float]  # (x, y, z, w) quaternion


@dataclass
class JointState:
    """Snapshot of joint positions (and optional velocities/efforts)."""

    positions: list[float]                       # radians
    velocities: Optional[list[float]] = None     # rad/s
    efforts: Optional[list[float]] = None        # N·m


class RobotArm(ABC):
    """Abstract robot arm driver.

    A concrete subclass (e.g. ``UR5Arm``, ``TM30sArm``) wraps a vendor SDK
    such as ``ur_rtde``. The scenario_runner / safety_guard layers depend
    only on this interface — never on a specific robot.
    """

    # ---- lifecycle ----

    @abstractmethod
    def connect(self) -> bool:
        """Open the connection to the robot. Return True on success."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the connection cleanly."""

    # ---- state ----

    @abstractmethod
    def get_joint_state(self) -> JointState:
        """Return the latest joint state."""

    @abstractmethod
    def get_tcp_pose(self) -> Pose:
        """Return the current TCP pose in the base frame."""

    @abstractmethod
    def is_protective_stopped(self) -> bool:
        """True while the robot is in a protective stop (per §12.2)."""

    # ---- motion ----

    @abstractmethod
    def move_joint(
        self,
        positions: list[float],
        vel_scale: float = 0.3,
        acc_scale: float = 0.3,
        blocking: bool = True,
    ) -> tuple[bool, str]:
        """Move all joints to absolute target positions (radians).

        vel_scale, acc_scale: dimensionless 0.0-1.0.
        Returns (success, message).
        """

    @abstractmethod
    def move_to_pose(
        self,
        pose: Pose,
        vel_scale: float = 0.3,
        acc_scale: float = 0.3,
        blocking: bool = True,
    ) -> tuple[bool, str]:
        """Move the TCP to an absolute pose in the base frame.

        Backs ``MoveToWaypoint.srv`` after the waypoint_store resolves a
        name to a Pose.
        vel_scale, acc_scale: dimensionless 0.0-1.0.
        """

    @abstractmethod
    def jog(
        self,
        frame: str,
        dxyz_m: tuple[float, float, float],
        drxryrz_rad: tuple[float, float, float],
        vel_scale: float = 0.3,
    ) -> tuple[bool, str]:
        """Relative jog. ``frame`` is "base" or "tool" (per §8 JogPose.srv).

        vel_scale: dimensionless 0.0-1.0.
        Note: srv carries mm/deg for human/LLM friendliness;
        the srv handler converts to m/rad before calling this method.
        """

    # ---- modes / safety ----

    @abstractmethod
    def set_freedrive(self, enable: bool) -> bool:
        """Enable or disable freedrive (manual teaching) mode."""

    @abstractmethod
    def emergency_stop(self, graceful: bool = True) -> bool:
        """Stop motion. graceful=True ramps down; False issues a hard stop."""

    @abstractmethod
    def recover_from_protective_stop(self) -> bool:
        """Unlock after a protective stop (per §12.2 auto-recovery flow)."""


class GripperDriver(ABC):
    """Abstract end-effector gripper driver.

    Method set mirrors ``SetGripper.srv`` actions
    {"open", "close", "grip", "release"} as discrete methods.
    """

    # ---- lifecycle ----

    @abstractmethod
    def connect(self) -> bool: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    # ---- actions ----

    @abstractmethod
    def open(self) -> tuple[bool, str]:
        """Move to fully open position."""

    @abstractmethod
    def close(self) -> tuple[bool, str]:
        """Move to fully closed position (no grip detection guarantee)."""

    @abstractmethod
    def grip(
        self,
        width_m: Optional[float] = None,
        force_n: Optional[float] = None,
    ) -> tuple[bool, bool, str]:
        """Close to grip an object.

        Returns (success, object_detected, message). Vendor defaults are used
        when ``width_m`` or ``force_n`` is None.
        Note: srv carries width in mm; the srv handler converts to meters
        before calling this method.
        """

    @abstractmethod
    def release(self) -> tuple[bool, str]:
        """Open to release a held object."""

    # ---- state ----

    @abstractmethod
    def is_object_detected(self) -> bool:
        """True while the gripper reports a held object."""
