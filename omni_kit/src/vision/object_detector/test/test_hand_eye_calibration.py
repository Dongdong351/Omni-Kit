from __future__ import annotations

import math

import pytest

from object_detector import hand_eye_calibration as hand_eye_module
from object_detector import solve_hand_eye_calibration
from object_detector.checkerboard import (
    DEFAULT_CHECKERBOARD_INNER_CORNERS,
    DEFAULT_CHECKERBOARD_SQUARE_SIZE_M,
)
from object_detector.hand_eye_calibration import (
    CalibrationSample,
    resolve_samples_from_mapping,
    sample_quality_report,
    solve_hand_eye,
    target_pose_statistics,
)
from object_detector.transforms import Transform, rotation_angle_deg


def _quat(axis, angle_rad):
    half = angle_rad * 0.5
    scale = math.sin(half)
    return (axis[0] * scale, axis[1] * scale, axis[2] * scale, math.cos(half))


def _checkerboard_sample_data(checkerboard=None):
    data = {
        "camera_intrinsics": {"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
        "samples": [
            {
                "id": "checkerboard_sample",
                "T_base_tool0": {
                    "translation_m": [0.0, 0.0, 0.0],
                    "rotation_xyzw": [0.0, 0.0, 0.0, 1.0],
                },
                "target_observation": {
                    "type": "checkerboard",
                    "image_path": "images/sample_01.png",
                },
            }
        ],
    }
    if checkerboard is not None:
        data["checkerboard"] = checkerboard
    return data


def _capture_checkerboard_specs(monkeypatch):
    captured = []

    def fake_estimate_checkerboard_pose(image_path, spec, camera, *, solvepnp_flag=None):
        captured.append(spec)
        return Transform.identity(), 0.1, spec.columns * spec.rows

    monkeypatch.setattr(hand_eye_module, "estimate_checkerboard_pose", fake_estimate_checkerboard_pose)
    return captured


def test_synthetic_hand_eye_recovers_tool0_to_camera_transform():
    pytest.importorskip("cv2")
    pytest.importorskip("numpy")
    tool0_to_camera = Transform.from_quaternion_translation(
        _quat((0.0, 0.0, 1.0), math.radians(18.0)),
        (0.035, -0.045, 0.082),
    )
    base_to_target = Transform.from_quaternion_translation(
        _quat((0.0, 1.0, 0.0), math.radians(-12.0)),
        (0.45, -0.18, 0.32),
    )

    samples = []
    axes = [
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        (0.707, 0.707, 0.0),
        (0.0, 0.707, 0.707),
        (0.707, 0.0, 0.707),
        (-0.707, 0.707, 0.0),
        (0.3, -0.4, 0.866),
    ]
    for index, axis in enumerate(axes):
        base_to_tool0 = Transform.from_quaternion_translation(
            _quat(axis, math.radians(12.0 + index * 9.0)),
            (0.25 + 0.02 * index, -0.12 + 0.015 * index, 0.18 + 0.01 * index),
        )
        camera_to_target = base_to_tool0.compose(tool0_to_camera).inverse().compose(base_to_target)
        samples.append(
            CalibrationSample(
                sample_id=f"sample_{index}",
                base_to_tool0=base_to_tool0,
                camera_to_target=camera_to_target,
            )
        )

    actual = solve_hand_eye(samples, method="TSAI")

    assert actual.translation == pytest.approx(tool0_to_camera.translation, abs=1e-5)
    assert rotation_angle_deg(tool0_to_camera, actual) == pytest.approx(0.0, abs=1e-3)
    stats = target_pose_statistics(samples, actual)
    assert stats["target_translation_rms_m"] == pytest.approx(0.0, abs=1e-5)


def test_sample_quality_report_marks_large_target_spread_candidate():
    samples = [
        CalibrationSample(
            sample_id=f"sample_{index}",
            base_to_tool0=Transform.identity(),
            camera_to_target=Transform.from_quaternion_translation(
                (0.0, 0.0, 0.0, 1.0),
                (0.0, 0.0, 0.0),
            ),
            reprojection_error_px=0.2,
        )
        for index in range(9)
    ]
    samples.append(
        CalibrationSample(
            sample_id="sample_far",
            base_to_tool0=Transform.identity(),
            camera_to_target=Transform.from_quaternion_translation(
                (0.0, 0.0, 0.0, 1.0),
                (1.0, 0.0, 0.0),
            ),
            reprojection_error_px=3.0,
        )
    )

    report = sample_quality_report(samples, Transform.identity())
    far = next(item for item in report if item["id"] == "sample_far")

    assert "target_translation_spread" in far["outlier_reasons"]
    assert "reprojection_error" in far["outlier_reasons"]


def test_checkerboard_samples_use_project_default_when_yaml_omits_geometry(monkeypatch):
    captured = _capture_checkerboard_specs(monkeypatch)

    samples = resolve_samples_from_mapping(_checkerboard_sample_data())

    assert len(samples) == 1
    assert captured[0].pattern_size == DEFAULT_CHECKERBOARD_INNER_CORNERS
    assert captured[0].square_size_m == pytest.approx(DEFAULT_CHECKERBOARD_SQUARE_SIZE_M)


def test_checkerboard_yaml_geometry_overrides_project_default(monkeypatch):
    captured = _capture_checkerboard_specs(monkeypatch)

    resolve_samples_from_mapping(
        _checkerboard_sample_data(
            {
                "inner_corners": [7, 6],
                "square_size_m": 0.025,
            }
        )
    )

    assert captured[0].pattern_size == (7, 6)
    assert captured[0].square_size_m == pytest.approx(0.025)


def test_checkerboard_cli_geometry_override_wins_over_yaml(monkeypatch):
    captured = _capture_checkerboard_specs(monkeypatch)
    args = solve_hand_eye_calibration.build_arg_parser().parse_args(
        [
            "--samples-file",
            "samples.yaml",
            "--output-file",
            "hand_eye.yaml",
            "--checkerboard-inner-corners",
            "11",
            "8",
            "--checkerboard-square-size-m",
            "0.02",
        ]
    )

    resolve_samples_from_mapping(
        _checkerboard_sample_data(
            {
                "inner_corners": [7, 6],
                "square_size_m": 0.025,
            }
        ),
        checkerboard_override=solve_hand_eye_calibration.checkerboard_override_from_args(args),
    )

    assert captured[0].pattern_size == (11, 8)
    assert captured[0].square_size_m == pytest.approx(0.02)


def test_circle_board_with_three_centers_is_rejected_for_calibration():
    data = {
        "samples": [
            {
                "id": "three_circle_verification_only",
                "T_base_tool0": {
                    "translation_m": [0.0, 0.0, 0.0],
                    "rotation_xyzw": [0.0, 0.0, 0.0, 1.0],
                },
                "target_observation": {
                    "type": "circle_board",
                    "camera_intrinsics": {"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
                    "object_points_m": [[0.0, 0.0, 0.0], [0.04, 0.0, 0.0], [0.0, 0.04, 0.0]],
                    "image_points_px": [[300.0, 220.0], [340.0, 221.0], [301.0, 260.0]],
                },
            }
        ]
    }

    with pytest.raises(ValueError, match="at least 4 known circle centers"):
        resolve_samples_from_mapping(data)
