from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from object_detector.calibration_io import read_yaml_file, write_yaml_file
from object_detector.checkerboard import CheckerboardSpec
from object_detector.ur5_kinematics import JOINT_NAMES, ordered_joint_positions_from_names


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture current UR5 joints and RealSense color image into a hand-eye samples YAML."
    )
    parser.add_argument("--samples-file", required=True, help="Output hand-eye samples YAML to create or append.")
    parser.add_argument("--sample-id", help="Sample id. Defaults to timestamp-based id.")
    parser.add_argument("--image-dir", default="images", help="Image directory relative to samples-file.")
    parser.add_argument("--joint-states-topic", default="/joint_states")
    parser.add_argument("--image-topic", default="/camera/color/image_raw")
    parser.add_argument("--camera-info-topic", default="/camera/color/camera_info")
    parser.add_argument("--timeout-sec", type=float, default=5.0)
    parser.add_argument(
        "--target-type",
        default="checkerboard",
        choices=["checkerboard"],
        help="Calibration target observation type written to YAML.",
    )
    return parser


def camera_info_to_intrinsics_dict(camera_info: Any) -> dict[str, Any]:
    matrix = list(camera_info.k)
    if len(matrix) != 9:
        raise ValueError("CameraInfo.k must contain 9 values.")
    return {
        "camera_matrix": [
            [float(matrix[0]), float(matrix[1]), float(matrix[2])],
            [float(matrix[3]), float(matrix[4]), float(matrix[5])],
            [float(matrix[6]), float(matrix[7]), float(matrix[8])],
        ],
        "dist_coeffs": [float(value) for value in getattr(camera_info, "d", [])],
    }


def append_sample_to_mapping(
    data: dict[str, Any] | None,
    *,
    sample_id: str,
    joint_positions_rad: list[float],
    image_path: str,
    camera_intrinsics: dict[str, Any],
    target_type: str = "checkerboard",
    captured_at: str | None = None,
    target_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root: dict[str, Any] = dict(data or {})
    root.setdefault("joint_names", list(JOINT_NAMES))
    root["camera_intrinsics"] = camera_intrinsics
    root.setdefault(
        "checkerboard",
        {
            "inner_corners": list(CheckerboardSpec.default().pattern_size),
            "square_size_m": CheckerboardSpec.default().square_size_m,
        },
    )
    samples = root.setdefault("samples", [])
    if not isinstance(samples, list):
        raise ValueError("samples-file root 'samples' must be a list.")
    if any(isinstance(item, dict) and item.get("id") == sample_id for item in samples):
        raise ValueError(f"sample id already exists: {sample_id}")
    item = {
        "id": sample_id,
        "joint_positions_rad": [float(value) for value in joint_positions_rad],
        "target_observation": {
            "type": target_type,
            "image_path": image_path,
        },
    }
    if captured_at:
        item["captured_at"] = captured_at
    if target_validation:
        item["target_validation"] = dict(target_validation)
    samples.append(item)
    return root


def _image_msg_to_cv_image(image_msg: Any):
    import cv2  # type: ignore
    import numpy as np  # type: ignore

    encoding = str(image_msg.encoding).lower()
    if encoding in {"rgb8", "bgr8", "8uc3"}:
        channels = 3
    elif encoding in {"mono8", "8uc1"}:
        channels = 1
    else:
        raise ValueError(f"unsupported image encoding for capture: {image_msg.encoding!r}")

    width = int(image_msg.width)
    height = int(image_msg.height)
    step = int(image_msg.step)
    row_width = width * channels
    if step < row_width:
        raise ValueError("image step is smaller than width * channels.")

    array = np.frombuffer(bytes(image_msg.data), dtype=np.uint8)
    expected_min = step * height
    if array.size < expected_min:
        raise ValueError("image data is shorter than height * step.")
    rows = array[:expected_min].reshape((height, step))
    pixels = rows[:, :row_width]

    if channels == 1:
        return pixels.reshape((height, width))
    image = pixels.reshape((height, width, channels))
    if encoding == "rgb8":
        return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    return image


class _HandEyeSampleCapturer:
    def __init__(self, *, joint_topic: str, image_topic: str, camera_info_topic: str):
        import rclpy  # type: ignore
        from rclpy.node import Node  # type: ignore
        from rclpy.qos import qos_profile_sensor_data  # type: ignore
        from sensor_msgs.msg import CameraInfo, Image, JointState  # type: ignore

        class CapturerNode(Node):
            def __init__(self):
                super().__init__("hand_eye_sample_capturer")
                self.latest_joints = None
                self.latest_image = None
                self.latest_camera_info = None
                self.create_subscription(JointState, joint_topic, self._on_joint_state, qos_profile_sensor_data)
                self.create_subscription(Image, image_topic, self._on_image, qos_profile_sensor_data)
                self.create_subscription(CameraInfo, camera_info_topic, self._on_camera_info, qos_profile_sensor_data)

            def _on_joint_state(self, msg):
                try:
                    self.latest_joints = ordered_joint_positions_from_names(msg.name, msg.position)
                except ValueError:
                    return

            def _on_image(self, msg):
                self.latest_image = msg

            def _on_camera_info(self, msg):
                self.latest_camera_info = msg

        self._rclpy = rclpy
        self.node = CapturerNode()

    def wait(self, timeout_sec: float):
        deadline = self.node.get_clock().now().nanoseconds + int(max(0.0, timeout_sec) * 1e9)
        while self._rclpy.ok():
            if self.node.latest_joints and self.node.latest_image and self.node.latest_camera_info:
                return self.node.latest_joints, self.node.latest_image, self.node.latest_camera_info
            self._rclpy.spin_once(self.node, timeout_sec=0.1)
            if self.node.get_clock().now().nanoseconds > deadline:
                missing = []
                if self.node.latest_joints is None:
                    missing.append("joint_states")
                if self.node.latest_image is None:
                    missing.append("color image")
                if self.node.latest_camera_info is None:
                    missing.append("camera_info")
                raise TimeoutError(f"timed out waiting for: {', '.join(missing)}")

    def close(self):
        self.node.destroy_node()


def _default_sample_id() -> str:
    return "sample_" + datetime.now().strftime("%Y%m%d_%H%M%S")


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        import cv2  # type: ignore
        import rclpy  # type: ignore

        samples_file = Path(args.samples_file)
        sample_id = args.sample_id or _default_sample_id()
        image_dir = Path(args.image_dir)
        if image_dir.is_absolute():
            raise ValueError("--image-dir must be relative to --samples-file.")
        relative_image_path = image_dir / f"{sample_id}.png"
        absolute_image_path = samples_file.parent / relative_image_path
        absolute_image_path.parent.mkdir(parents=True, exist_ok=True)

        rclpy.init(args=None)
        capturer = _HandEyeSampleCapturer(
            joint_topic=args.joint_states_topic,
            image_topic=args.image_topic,
            camera_info_topic=args.camera_info_topic,
        )
        try:
            joints, image_msg, camera_info = capturer.wait(args.timeout_sec)
        finally:
            capturer.close()
            rclpy.shutdown()

        image = _image_msg_to_cv_image(image_msg)
        if not cv2.imwrite(str(absolute_image_path), image):
            raise RuntimeError(f"failed to write image: {absolute_image_path}")

        existing = read_yaml_file(samples_file) if samples_file.exists() else {}
        if existing is not None and not isinstance(existing, dict):
            raise ValueError("samples-file must contain a mapping when it already exists.")
        updated = append_sample_to_mapping(
            existing,
            sample_id=sample_id,
            joint_positions_rad=list(joints),
            image_path=relative_image_path.as_posix(),
            camera_intrinsics=camera_info_to_intrinsics_dict(camera_info),
            target_type=args.target_type,
            captured_at=datetime.now().astimezone().isoformat(),
        )
        write_yaml_file(samples_file, updated)
        print(f"captured {sample_id}")
        print(f"image: {absolute_image_path}")
        print(f"samples_file: {samples_file}")
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"capture_hand_eye_sample failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
