"""UR5Arm — concrete RobotArm driver backed by ur_rtde.

Per the unit policy in PROJECT_BRIEF §8 / D-13 this class is SI-only:
- linear: meters
- angular: radians
- forces: newtons
- vel_scale / acc_scale: dimensionless 0.0..1.0

Conversion to/from voice_robot_interfaces (mm/deg) happens in the
driver node's srv handlers, not here.
"""

import logging
from typing import Optional

from rtde_control import RTDEControlInterface
from rtde_receive import RTDEReceiveInterface

from robot_arm_base.base import JointState, Pose, RobotArm

from .dashboard import UR5Dashboard
from .units import axis_angle_to_quat, quat_to_axis_angle


_log = logging.getLogger(__name__)


# Conservative absolute motion limits. vel_scale=1.0 maps to these.
# TODO(Q1): once safety.yaml is populated, load these from there instead.
MAX_JOINT_SPEED_RAD_S = 1.047       # 60 deg/s — matches PROJECT_BRIEF §12.1 default
MAX_JOINT_ACCEL_RAD_S2 = 1.396      # 80 deg/s^2
MAX_TCP_SPEED_M_S = 0.25            # 250 mm/s — matches PROJECT_BRIEF §12.1
MAX_TCP_ACCEL_M_S2 = 1.20

# Stop deceleration values (graceful vs hard). Joint values are rad/s^2,
# linear values are m/s^2. Tuned conservatively.
STOP_DECEL_GRACEFUL_J = 2.0
STOP_DECEL_HARD_J = 8.0
STOP_DECEL_GRACEFUL_L = 1.0
STOP_DECEL_HARD_L = 5.0


def _clamp01(x: float) -> float:
    if x < 0.0:
        return 0.0
    if x > 1.0:
        return 1.0
    return x


class UR5Arm(RobotArm):
    """RobotArm implementation for UR5 CB3 via ur_rtde.

    Works with both URSim 3.15.8 and the real PolyScope 3.15.8 controller —
    only the IP differs.
    """

    def __init__(self, robot_ip: str):
        self._robot_ip = robot_ip
        self._rtde_c: Optional[RTDEControlInterface] = None
        self._rtde_r: Optional[RTDEReceiveInterface] = None
        self._dashboard = UR5Dashboard(robot_ip)
        # Track the most recent move type so emergency_stop can choose
        # stopJ vs stopL.
        self._last_move_was_linear = False

    # ---- lifecycle ----

    def connect(self) -> bool:
        if self._rtde_c is not None:
            try:
                if self._rtde_c.isConnected() and self._rtde_r is not None and self._rtde_r.isConnected():
                    return True
            except Exception:
                pass
        try:
            self._rtde_c = RTDEControlInterface(self._robot_ip)
            self._rtde_r = RTDEReceiveInterface(self._robot_ip)
        except Exception as exc:
            _log.error("UR5Arm connect failed (%s): %s", self._robot_ip, exc)
            self._rtde_c = None
            self._rtde_r = None
            return False
        # Dashboard is best-effort: not having it shouldn't kill motion control,
        # but we want it for protective-stop recovery.
        self._dashboard.connect()
        return True

    def disconnect(self) -> None:
        for attr in ("_rtde_c", "_rtde_r"):
            obj = getattr(self, attr)
            if obj is None:
                continue
            try:
                if obj.isConnected():
                    obj.disconnect()
            except Exception:
                pass
            setattr(self, attr, None)
        try:
            self._dashboard.disconnect()
        except Exception:
            pass

    # ---- state ----

    def get_joint_state(self) -> JointState:
        self._require_connected()
        positions = list(self._rtde_r.getActualQ())
        try:
            velocities = list(self._rtde_r.getActualQd())
        except Exception:
            velocities = None
        return JointState(positions=positions, velocities=velocities)

    def get_tcp_pose(self) -> Pose:
        self._require_connected()
        x, y, z, rx, ry, rz = self._rtde_r.getActualTCPPose()
        qx, qy, qz, qw = axis_angle_to_quat(rx, ry, rz)
        return Pose(position=(x, y, z), orientation=(qx, qy, qz, qw))

    def is_protective_stopped(self) -> bool:
        if self._rtde_r is None:
            return False
        try:
            return bool(self._rtde_r.isProtectiveStopped())
        except Exception:
            return False

    # ---- motion ----

    def move_joint(
        self,
        positions: list[float],
        vel_scale: float = 0.3,
        acc_scale: float = 0.3,
        blocking: bool = True,
    ) -> tuple[bool, str]:
        self._require_connected()
        if len(positions) != 6:
            return False, f"expected 6 joint positions, got {len(positions)}"
        speed = MAX_JOINT_SPEED_RAD_S * _clamp01(vel_scale)
        accel = MAX_JOINT_ACCEL_RAD_S2 * _clamp01(acc_scale)
        try:
            self._rtde_c.moveJ(list(positions), speed, accel, asynchronous=not blocking)
            self._last_move_was_linear = False
            return True, "moveJ accepted"
        except Exception as exc:
            return False, f"moveJ failed: {exc}"

    def move_to_pose(
        self,
        pose: Pose,
        vel_scale: float = 0.3,
        acc_scale: float = 0.3,
        blocking: bool = True,
    ) -> tuple[bool, str]:
        self._require_connected()
        rx, ry, rz = quat_to_axis_angle(*pose.orientation)
        target = [pose.position[0], pose.position[1], pose.position[2], rx, ry, rz]
        speed = MAX_TCP_SPEED_M_S * _clamp01(vel_scale)
        accel = MAX_TCP_ACCEL_M_S2 * _clamp01(acc_scale)
        try:
            self._rtde_c.moveL(target, speed, accel, asynchronous=not blocking)
            self._last_move_was_linear = True
            return True, "moveL accepted"
        except Exception as exc:
            return False, f"moveL failed: {exc}"

    def jog(
        self,
        frame: str,
        dxyz_m: tuple[float, float, float],
        drxryrz_rad: tuple[float, float, float],
        vel_scale: float = 0.3,
    ) -> tuple[bool, str]:
        self._require_connected()
        if frame not in ("base", "tool"):
            return False, f"unsupported frame: {frame}"
        try:
            cur = list(self._rtde_r.getActualTCPPose())
        except Exception as exc:
            return False, f"could not read TCP pose: {exc}"
        if frame == "base":
            target = [
                cur[0] + dxyz_m[0],
                cur[1] + dxyz_m[1],
                cur[2] + dxyz_m[2],
                cur[3] + drxryrz_rad[0],
                cur[4] + drxryrz_rad[1],
                cur[5] + drxryrz_rad[2],
            ]
        else:
            try:
                target = list(self._rtde_c.poseTrans(
                    cur,
                    [
                        dxyz_m[0], dxyz_m[1], dxyz_m[2],
                        drxryrz_rad[0], drxryrz_rad[1], drxryrz_rad[2],
                    ],
                ))
            except Exception as exc:
                return False, f"poseTrans (tool jog) failed: {exc}"
        speed = MAX_TCP_SPEED_M_S * _clamp01(vel_scale)
        try:
            self._rtde_c.moveL(target, speed, MAX_TCP_ACCEL_M_S2)
            self._last_move_was_linear = True
            return True, "jog accepted"
        except Exception as exc:
            return False, f"jog moveL failed: {exc}"

    # ---- modes / safety ----

    def set_freedrive(self, enable: bool) -> bool:
        self._require_connected()
        try:
            if enable:
                self._rtde_c.teachMode()
            else:
                self._rtde_c.endTeachMode()
            return True
        except Exception as exc:
            _log.error("freedrive toggle failed: %s", exc)
            return False

    def emergency_stop(self, graceful: bool = True) -> bool:
        # ur_rtde supports calling stopJ/stopL from another thread while a
        # blocking move is in progress on the same instance.
        if self._rtde_c is None:
            # No control session — try the dashboard as a last resort.
            return self._dashboard.stop_program()
        try:
            if self._last_move_was_linear:
                decel = STOP_DECEL_GRACEFUL_L if graceful else STOP_DECEL_HARD_L
                self._rtde_c.stopL(decel)
            else:
                decel = STOP_DECEL_GRACEFUL_J if graceful else STOP_DECEL_HARD_J
                self._rtde_c.stopJ(decel)
            return True
        except Exception as exc:
            _log.warning(
                "stopJ/stopL failed (%s); falling back to dashboard stop", exc
            )
            return self._dashboard.stop_program()

    def recover_from_protective_stop(self) -> bool:
        if not self._dashboard.unlock_protective_stop():
            return False
        # CB3 typically requires re-establishing the RTDE control session
        # after a protective stop unlock.
        try:
            if self._rtde_c is not None and self._rtde_c.isConnected():
                self._rtde_c.disconnect()
        except Exception:
            pass
        try:
            self._rtde_c = RTDEControlInterface(self._robot_ip)
            return True
        except Exception as exc:
            _log.error("re-create RTDEControlInterface failed: %s", exc)
            return False

    # ---- helpers ----

    def _require_connected(self) -> None:
        if self._rtde_c is None or self._rtde_r is None:
            raise RuntimeError("UR5Arm not connected — call connect() first")
