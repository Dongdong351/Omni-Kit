"""Pose 좌표 변환 유틸 — quaternion ↔ RPY 등 순수 함수."""
from __future__ import annotations

import math
from typing import Tuple


def quat_to_rpy_deg(qx: float, qy: float, qz: float, qw: float) -> Tuple[float, float, float]:
    """Quaternion → roll/pitch/yaw degrees (XYZ intrinsic).

    ±180° 경계 안정화: quaternion에서 q와 -q는 같은 회전이지만 broadcaster가
    매 publish마다 둘 중 무엇을 보낼지 비결정. atan2 결과가 +π/-π 사이를 토글하며
    evt/status currentRot*의 부호가 명령마다 깜빡이는 현상이 있었음. 수학적으로
    동치인 -180° → +180°로 통일해 frontend가 안정된 값을 받음.
    """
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
    return (
        _stabilize_180(math.degrees(roll)),
        _stabilize_180(math.degrees(pitch)),
        _stabilize_180(math.degrees(yaw)),
    )


def _stabilize_180(deg: float, eps: float = 1e-3) -> float:
    """-180° 이하 결과를 +180°로 매핑 (둘은 동치 회전)."""
    if deg <= -180.0 + eps:
        return 180.0
    return deg


def rpy_deg_to_quat(roll_deg: float, pitch_deg: float, yaw_deg: float) -> Tuple[float, float, float, float]:
    """Roll/Pitch/Yaw degrees → quaternion (qx, qy, qz, qw). XYZ intrinsic.

    quat_to_rpy_deg의 역변환. ROS PoseStamped.pose.orientation 생성용.
    """
    r = math.radians(roll_deg) / 2.0
    p = math.radians(pitch_deg) / 2.0
    y = math.radians(yaw_deg) / 2.0
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    qw = cr * cp * cy + sr * sp * sy
    qx = sr * cp * cy - cr * sp * sy
    qy = cr * sp * cy + sr * cp * sy
    qz = cr * cp * sy - sr * sp * cy
    return qx, qy, qz, qw
