"""Unit conversions for the UR5 driver.

Per D-13: this is the *only* place where mm/deg <-> m/rad conversions
happen on the ur5_arm side. The driver node's srv handlers import
these helpers; the UR5Arm class itself stays SI-only.

Also provides quaternion <-> axis-angle helpers because UR's pose
representation is [x, y, z, rx, ry, rz] (axis-angle vector) while
ROS geometry_msgs/Pose uses a quaternion.
"""

import math


MM_PER_M = 1000.0


def mm_to_m(x_mm: float) -> float:
    return x_mm / MM_PER_M


def m_to_mm(x_m: float) -> float:
    return x_m * MM_PER_M


def deg_to_rad(x_deg: float) -> float:
    return math.radians(x_deg)


def rad_to_deg(x_rad: float) -> float:
    return math.degrees(x_rad)


def quat_to_axis_angle(
    qx: float, qy: float, qz: float, qw: float
) -> tuple[float, float, float]:
    """ROS quaternion -> axis-angle vector [rx, ry, rz] (radians).

    The returned vector encodes axis * angle, matching URScript's pose format.
    """
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm < 1e-12:
        return (0.0, 0.0, 0.0)
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    qw = max(-1.0, min(1.0, qw))
    angle = 2.0 * math.acos(qw)
    s = math.sqrt(max(0.0, 1.0 - qw * qw))
    if s < 1e-9:
        return (0.0, 0.0, 0.0)
    return (qx / s * angle, qy / s * angle, qz / s * angle)


def axis_angle_to_quat(
    rx: float, ry: float, rz: float
) -> tuple[float, float, float, float]:
    """Axis-angle vector -> ROS quaternion (x, y, z, w)."""
    angle = math.sqrt(rx * rx + ry * ry + rz * rz)
    if angle < 1e-9:
        return (0.0, 0.0, 0.0, 1.0)
    half = angle * 0.5
    s = math.sin(half) / angle
    return (rx * s, ry * s, rz * s, math.cos(half))
