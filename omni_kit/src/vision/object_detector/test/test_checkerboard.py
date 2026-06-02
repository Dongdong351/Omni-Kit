from __future__ import annotations

import math

import pytest

from object_detector.checkerboard import (
    CameraIntrinsics,
    CheckerboardSpec,
    checkerboard_object_points,
    estimate_pose_from_points,
)
from object_detector.transforms import Transform, rotation_angle_deg


def test_checkerboard_object_points_use_column_then_row_order():
    spec = CheckerboardSpec(columns=3, rows=2, square_size_m=0.025)

    points = checkerboard_object_points(spec)

    assert points == [
        (0.0, 0.0, 0.0),
        (0.025, 0.0, 0.0),
        (0.05, 0.0, 0.0),
        (0.0, 0.025, 0.0),
        (0.025, 0.025, 0.0),
        (0.05, 0.025, 0.0),
    ]


def test_solvepnp_recovers_checkerboard_pose_from_projected_points():
    pytest.importorskip("cv2")
    pytest.importorskip("numpy")
    camera = CameraIntrinsics(
        camera_matrix=((600.0, 0.0, 320.0), (0.0, 610.0, 240.0), (0.0, 0.0, 1.0)),
        dist_coeffs=(0.0, 0.0, 0.0, 0.0, 0.0),
    )
    board = CheckerboardSpec(columns=7, rows=6, square_size_m=0.03)
    expected = Transform.from_quaternion_translation(
        (0.05, -0.02, 0.03, math.sqrt(1.0 - 0.05**2 - 0.02**2 - 0.03**2)),
        (0.08, -0.04, 0.7),
    )
    image_points = []
    for point in checkerboard_object_points(board):
        x, y, z = expected.transform_point(point)
        image_points.append(
            (
                camera.camera_matrix[0][0] * x / z + camera.camera_matrix[0][2],
                camera.camera_matrix[1][1] * y / z + camera.camera_matrix[1][2],
            )
        )

    actual, reprojection_error_px = estimate_pose_from_points(
        checkerboard_object_points(board),
        image_points,
        camera,
    )

    assert actual.translation == pytest.approx(expected.translation, abs=1e-5)
    assert rotation_angle_deg(expected, actual) == pytest.approx(0.0, abs=1e-3)
    assert reprojection_error_px == pytest.approx(0.0, abs=1e-3)
