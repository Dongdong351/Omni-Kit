"""mm/deg ↔ m/rad 변환 + RPY ↔ quaternion 헬퍼.

프로젝트 단위 정책: srv/msg/action 입력은 mm/deg, 내부는 m/rad.
변환은 action 서버 핸들러 1곳에서만 수행 (ur5_arm_driver/units.py와 동일 정책).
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


def rpy_to_quat(
    roll_rad: float, pitch_rad: float, yaw_rad: float
) -> tuple[float, float, float, float]:
    """RPY (XYZ-extrinsic = ZYX-intrinsic) → quaternion (x, y, z, w).

    ROS 표준과 일치 (tf2의 Quaternion::setRPY와 동일).
    """
    cr = math.cos(roll_rad * 0.5)
    sr = math.sin(roll_rad * 0.5)
    cp = math.cos(pitch_rad * 0.5)
    sp = math.sin(pitch_rad * 0.5)
    cy = math.cos(yaw_rad * 0.5)
    sy = math.sin(yaw_rad * 0.5)

    qx = sr * cp * cy - cr * sp * sy
    qy = cr * sp * cy + sr * cp * sy
    qz = cr * cp * sy - sr * sp * cy
    qw = cr * cp * cy + sr * sp * sy
    return (qx, qy, qz, qw)


def quat_to_rpy(
    qx: float, qy: float, qz: float, qw: float
) -> tuple[float, float, float]:
    """Quaternion (x, y, z, w) → RPY (roll, pitch, yaw) in radians."""
    sinr_cosp = 2.0 * (qw * qx + qy * qz)
    cosr_cosp = 1.0 - 2.0 * (qx * qx + qy * qy)
    roll = math.atan2(sinr_cosp, cosr_cosp)

    sinp = 2.0 * (qw * qy - qz * qx)
    if abs(sinp) >= 1.0:
        pitch = math.copysign(math.pi / 2.0, sinp)
    else:
        pitch = math.asin(sinp)

    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw = math.atan2(siny_cosp, cosy_cosp)
    return (roll, pitch, yaw)
