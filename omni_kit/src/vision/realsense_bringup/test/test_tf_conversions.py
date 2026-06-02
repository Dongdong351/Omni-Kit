from __future__ import annotations

from math import sqrt

import pytest

from realsense_bringup.tf_conversions import (
    column_major_rotation_to_matrix,
    quaternion_xyzw_from_column_major_rotation,
)


def test_column_major_rotation_to_matrix_uses_librealsense_layout():
    rotation = [1, 2, 3, 4, 5, 6, 7, 8, 9]

    matrix = column_major_rotation_to_matrix(rotation)

    assert matrix == (
        (1.0, 4.0, 7.0),
        (2.0, 5.0, 8.0),
        (3.0, 6.0, 9.0),
    )


def test_quaternion_from_identity_rotation():
    qx, qy, qz, qw = quaternion_xyzw_from_column_major_rotation(
        [1, 0, 0, 0, 1, 0, 0, 0, 1]
    )

    assert qx == pytest.approx(0.0)
    assert qy == pytest.approx(0.0)
    assert qz == pytest.approx(0.0)
    assert qw == pytest.approx(1.0)


def test_quaternion_from_z_axis_90_degree_rotation():
    half_sqrt = sqrt(0.5)
    qx, qy, qz, qw = quaternion_xyzw_from_column_major_rotation(
        [0, 1, 0, -1, 0, 0, 0, 0, 1]
    )

    assert qx == pytest.approx(0.0)
    assert qy == pytest.approx(0.0)
    assert qz == pytest.approx(half_sqrt)
    assert qw == pytest.approx(half_sqrt)
