"""force_n_to_percent 단위 변환 테스트."""

import pytest

from onrobot_gripper_service.gripper_service_node import force_n_to_percent


# 2FG7 spec: max=140N, min=20N
MAX = 140.0
MIN = 20.0


def test_max_force_to_100_percent():
    assert force_n_to_percent(140.0, MAX, MIN) == pytest.approx(100.0)


def test_min_force_in_range():
    # 20N → 20/140 = 14.286%
    assert force_n_to_percent(20.0, MAX, MIN) == pytest.approx(14.286, rel=1e-3)


def test_below_min_clamped_to_min():
    # 5N (min 20 미만) → clamp to 20 → 14.286%
    assert force_n_to_percent(5.0, MAX, MIN) == pytest.approx(14.286, rel=1e-3)


def test_above_max_clamped_to_max():
    # 200N (max 140 초과) → clamp to 140 → 100%
    assert force_n_to_percent(200.0, MAX, MIN) == pytest.approx(100.0)


def test_mid_range():
    # 70N → 50%
    assert force_n_to_percent(70.0, MAX, MIN) == pytest.approx(50.0)


def test_zero_force_clamps_to_min():
    # 0N → clamp to 20 → 14.286%
    assert force_n_to_percent(0.0, MAX, MIN) == pytest.approx(14.286, rel=1e-3)


def test_negative_force_clamps_to_min():
    assert force_n_to_percent(-50.0, MAX, MIN) == pytest.approx(14.286, rel=1e-3)
