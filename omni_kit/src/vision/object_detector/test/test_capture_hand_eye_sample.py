from __future__ import annotations

from types import SimpleNamespace

import pytest

from object_detector.capture_hand_eye_sample import (
    append_sample_to_mapping,
    camera_info_to_intrinsics_dict,
)
from object_detector.capture_hand_eye_samples_interactive import (
    default_samples_file,
    next_sample_id,
)
from object_detector.ur5_kinematics import (
    JOINT_NAMES,
    PICK_READY_JOINT_POSITIONS_RAD,
    ordered_joint_positions_from_names,
)


def test_ordered_joint_positions_from_names_reorders_joint_state_message():
    names = list(reversed(JOINT_NAMES))
    positions = list(reversed(PICK_READY_JOINT_POSITIONS_RAD))

    ordered = ordered_joint_positions_from_names(names, positions)

    assert ordered == pytest.approx(PICK_READY_JOINT_POSITIONS_RAD)


def test_camera_info_to_intrinsics_dict_uses_ros_camera_matrix():
    camera_info = SimpleNamespace(
        k=[600.0, 0.0, 320.0, 0.0, 610.0, 240.0, 0.0, 0.0, 1.0],
        d=[0.1, 0.01, 0.0, 0.0, 0.0],
    )

    intrinsics = camera_info_to_intrinsics_dict(camera_info)

    assert intrinsics["camera_matrix"] == [
        [600.0, 0.0, 320.0],
        [0.0, 610.0, 240.0],
        [0.0, 0.0, 1.0],
    ]
    assert intrinsics["dist_coeffs"] == [0.1, 0.01, 0.0, 0.0, 0.0]


def test_append_sample_to_mapping_creates_solver_compatible_yaml():
    data = append_sample_to_mapping(
        None,
        sample_id="sample_01",
        joint_positions_rad=list(PICK_READY_JOINT_POSITIONS_RAD),
        image_path="images/sample_01.png",
        camera_intrinsics={"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
        captured_at="2026-05-07T00:00:00+09:00",
    )

    assert data["joint_names"] == list(JOINT_NAMES)
    assert data["checkerboard"]["inner_corners"] == [15, 7]
    assert data["samples"][0]["target_observation"] == {
        "type": "checkerboard",
        "image_path": "images/sample_01.png",
    }
    assert data["samples"][0]["joint_positions_rad"] == pytest.approx(PICK_READY_JOINT_POSITIONS_RAD)


def test_append_sample_to_mapping_can_record_capture_validation():
    data = append_sample_to_mapping(
        None,
        sample_id="sample_01",
        joint_positions_rad=list(PICK_READY_JOINT_POSITIONS_RAD),
        image_path="images/sample_01.png",
        camera_intrinsics={"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
        target_validation={"checkerboard_detected": True, "reprojection_error_px": 0.25},
    )

    assert data["samples"][0]["target_validation"] == {
        "checkerboard_detected": True,
        "reprojection_error_px": 0.25,
    }


def test_append_sample_to_mapping_rejects_duplicate_id():
    data = append_sample_to_mapping(
        None,
        sample_id="sample_01",
        joint_positions_rad=list(PICK_READY_JOINT_POSITIONS_RAD),
        image_path="images/sample_01.png",
        camera_intrinsics={"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
    )

    with pytest.raises(ValueError, match="already exists"):
        append_sample_to_mapping(
            data,
            sample_id="sample_01",
            joint_positions_rad=list(PICK_READY_JOINT_POSITIONS_RAD),
            image_path="images/sample_01b.png",
            camera_intrinsics={"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0},
        )


def test_interactive_default_samples_file_uses_private_session_directory():
    assert default_samples_file("session_01").as_posix() == "private/hand_eye/session_01/hand_eye_samples.yaml"


def test_next_sample_id_skips_existing_ids():
    data = {"samples": [{"id": "sample_01"}, {"id": "sample_02"}]}

    assert next_sample_id(data, prefix="sample", start_index=1, width=2) == "sample_03"
