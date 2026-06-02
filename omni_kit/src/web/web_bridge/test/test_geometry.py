"""geometry.quat_to_rpy_deg ±180° 안정화 단위 테스트.

quaternion에서 q와 -q는 같은 회전이라 broadcaster가 매 publish마다 둘 중
무엇을 보낼지 비결정 — atan2 결과가 +π/-π 사이를 토글하며 evt/status
currentRot*의 부호가 명령마다 깜빡이는 현상이 있었음. _stabilize_180으로
-180° 이하 → +180°로 통일해 frontend가 안정된 값을 받는지 회귀 방지.
"""

import math

import pytest

from web_bridge.geometry import quat_to_rpy_deg, rpy_deg_to_quat


# ── q vs -q 동치 회전이 같은 값으로 ─────────────────────────────────


def test_q_and_neg_q_give_same_roll_pitch_yaw():
    """같은 회전을 표현하는 q와 -q가 같은 (roll, pitch, yaw) 반환."""
    q = math.sqrt(2) / 2
    # (roll=180°, pitch=0, yaw=90°) 의 한 quaternion 표현
    r1, p1, y1 = quat_to_rpy_deg(q, q, 0.0, 0.0)
    # 같은 회전의 -q 표현
    r2, p2, y2 = quat_to_rpy_deg(-q, -q, 0.0, 0.0)
    assert abs(r1 - r2) < 1e-6, f"roll 다름: {r1} vs {r2}"
    assert abs(p1 - p2) < 1e-6, f"pitch 다름: {p1} vs {p2}"
    assert abs(y1 - y2) < 1e-6, f"yaw 다름: {y1} vs {y2}"


def test_q_at_180_boundary_returns_positive_180():
    """±180° 경계에서 항상 +180° 반환 (음수 -180°가 아니라)."""
    q = math.sqrt(2) / 2
    roll, _, _ = quat_to_rpy_deg(q, q, 0.0, 0.0)
    assert roll == 180.0
    roll, _, _ = quat_to_rpy_deg(-q, -q, 0.0, 0.0)
    assert roll == 180.0


# ── 정상 값 보존 (경계 밖) ─────────────────────────────────────────


def test_roll_neg_179_preserved():
    """roll=-179°는 -180°에 가깝지만 경계 안. eps(1e-3) 밖이라 그대로 유지."""
    quat = rpy_deg_to_quat(-179.0, 0.0, 0.0)
    roll, _, _ = quat_to_rpy_deg(*quat)
    assert abs(roll - (-179.0)) < 1e-6


def test_roll_pos_179_preserved():
    """roll=+179°는 정상값 — 보존."""
    quat = rpy_deg_to_quat(179.0, 0.0, 0.0)
    roll, _, _ = quat_to_rpy_deg(*quat)
    assert abs(roll - 179.0) < 1e-6


def test_yaw_neg_180_normalized_to_pos_180():
    """yaw도 동일 정규화 — -180° → +180°."""
    quat = rpy_deg_to_quat(0.0, 0.0, -180.0)
    _, _, yaw = quat_to_rpy_deg(*quat)
    assert yaw == 180.0


def test_identity_quat_returns_zero_rpy():
    """identity quaternion → (0, 0, 0). 경계 아닌 정상 케이스."""
    r, p, y = quat_to_rpy_deg(0.0, 0.0, 0.0, 1.0)
    assert abs(r) < 1e-6
    assert abs(p) < 1e-6
    assert abs(y) < 1e-6


# ── round-trip ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "roll,pitch,yaw",
    [
        (0.0, 0.0, 0.0),
        (45.0, 30.0, 60.0),
        (-90.0, 0.0, 45.0),
        (179.0, 0.0, -90.0),
    ],
)
def test_rpy_to_quat_to_rpy_round_trip(roll, pitch, yaw):
    """rpy → quat → rpy 왕복 시 원래 값 보존 (경계 외 정상 값)."""
    quat = rpy_deg_to_quat(roll, pitch, yaw)
    r, p, y = quat_to_rpy_deg(*quat)
    assert abs(r - roll) < 1e-6
    assert abs(p - pitch) < 1e-6
    assert abs(y - yaw) < 1e-6
