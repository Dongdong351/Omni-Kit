from __future__ import annotations

import textwrap

import pytest

from object_detector.calibration_io import load_hand_eye_calibration
from object_detector.publish_hand_eye_tf import parse_args


def test_measured_hand_eye_yaml_validates(tmp_path):
    path = tmp_path / "hand_eye.yaml"
    path.write_text(
        textwrap.dedent(
            """
            hand_eye_calibration:
              parent_frame: tool0
              child_frame: camera_color_optical_frame
              translation_m: [0.01, -0.02, 0.03]
              rotation_xyzw: [0.0, 0.0, 0.0, 1.0]
              status: measured
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    calibration = load_hand_eye_calibration(path)

    assert calibration.parent_frame == "tool0"
    assert calibration.child_frame == "camera_color_optical_frame"
    assert calibration.transform.translation == pytest.approx((0.01, -0.02, 0.03))


def test_pending_hand_eye_yaml_requires_explicit_allowance(tmp_path):
    path = tmp_path / "pending.yaml"
    path.write_text(
        textwrap.dedent(
            """
            hand_eye_calibration:
              parent_frame: tool0
              child_frame: camera_color_optical_frame
              translation_m: [0.0, 0.0, 0.0]
              rotation_xyzw: [0.0, 0.0, 0.0, 1.0]
              status: pending_measurement
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="expected 'measured'"):
        load_hand_eye_calibration(path)

    calibration = load_hand_eye_calibration(path, require_measured=False)
    assert calibration.status == "pending_measurement"


def test_publish_hand_eye_tf_accepts_ros_launch_arguments():
    args, ros_args = parse_args(
        [
            "--allow-pending",
            "true",
            "--ros-args",
            "-r",
            "__node:=hand_eye_static_tf_publisher",
        ]
    )

    assert args.allow_pending is True
    assert ros_args == ["--ros-args", "-r", "__node:=hand_eye_static_tf_publisher"]
