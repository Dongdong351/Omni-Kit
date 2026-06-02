from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass

from object_detector.calibration_io import load_hand_eye_calibration
from object_detector.publish_hand_eye_tf import default_config_file


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate hand-eye YAML and optionally lookup ROS TF.")
    parser.add_argument("--config-file", default=default_config_file(), help="Hand-eye calibration YAML.")
    parser.add_argument(
        "--allow-pending",
        action="store_true",
        help="Accept pending_measurement/placeholder/estimated YAML during validation.",
    )
    parser.add_argument(
        "--lookup-base-camera",
        action="store_true",
        help="Lookup base_frame -> camera_frame with tf2 after validating the YAML.",
    )
    parser.add_argument("--base-frame", default="base_link")
    parser.add_argument("--camera-frame", default=None, help="Defaults to child_frame from the calibration YAML.")
    parser.add_argument("--timeout-sec", type=float, default=5.0)
    parser.add_argument(
        "--check-pointcloud-transform",
        action="store_true",
        help="Receive one PointCloud2 and verify it can be transformed into base_frame.",
    )
    parser.add_argument("--pointcloud-topic", default="/camera/depth/color/points")
    parser.add_argument("--pointcloud-timeout-sec", type=float, default=5.0)
    return parser


@dataclass(frozen=True)
class _TfLookupResult:
    parent_frame: str
    child_frame: str
    translation_m: tuple[float, float, float]
    rotation_xyzw: tuple[float, float, float, float]

    def format(self) -> str:
        t = self.translation_m
        q = self.rotation_xyzw
        return (
            f"{self.parent_frame} -> {self.child_frame}: "
            f"translation_m=[{t[0]:.6f}, {t[1]:.6f}, {t[2]:.6f}], "
            f"rotation_xyzw=[{q[0]:.6f}, {q[1]:.6f}, {q[2]:.6f}, {q[3]:.6f}]"
        )


def _transform_to_lookup_result(transform, parent_frame: str, child_frame: str) -> _TfLookupResult:
    t = transform.transform.translation
    q = transform.transform.rotation
    return _TfLookupResult(
        parent_frame=parent_frame,
        child_frame=child_frame,
        translation_m=(float(t.x), float(t.y), float(t.z)),
        rotation_xyzw=(float(q.x), float(q.y), float(q.z), float(q.w)),
    )


def _wait_for_transform(buffer, node, target_frame: str, source_frame: str, timeout_sec: float):
    import rclpy  # type: ignore
    from tf2_ros import TransformException  # type: ignore

    deadline = time.monotonic() + max(0.0, timeout_sec)
    last_error: Exception | None = None
    while time.monotonic() <= deadline:
        try:
            return buffer.lookup_transform(target_frame, source_frame, rclpy.time.Time())
        except TransformException as exc:
            last_error = exc
            rclpy.spin_once(node, timeout_sec=0.1)
    raise RuntimeError(f"timed out waiting for TF {target_frame} -> {source_frame}: {last_error}")


def _first_xyz_from_cloud(cloud) -> tuple[float, float, float]:
    from sensor_msgs_py import point_cloud2  # type: ignore

    points = point_cloud2.read_points(cloud, field_names=("x", "y", "z"), skip_nans=True)
    if hasattr(points, "dtype") and getattr(points.dtype, "names", None):
        if len(points) == 0:
            raise RuntimeError("transformed pointcloud has no finite xyz points.")
        first = points[0]
        return (float(first["x"]), float(first["y"]), float(first["z"]))
    for point in points:
        return (float(point[0]), float(point[1]), float(point[2]))
    raise RuntimeError("transformed pointcloud has no finite xyz points.")


def _wait_for_pointcloud(node, topic: str, timeout_sec: float):
    import rclpy  # type: ignore
    from rclpy.qos import qos_profile_sensor_data  # type: ignore
    from sensor_msgs.msg import PointCloud2  # type: ignore

    latest = {"cloud": None}

    def _on_cloud(msg):
        latest["cloud"] = msg

    subscription = node.create_subscription(PointCloud2, topic, _on_cloud, qos_profile_sensor_data)
    deadline = time.monotonic() + max(0.0, timeout_sec)
    try:
        while time.monotonic() <= deadline:
            if latest["cloud"] is not None:
                return latest["cloud"]
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        node.destroy_subscription(subscription)
    raise RuntimeError(f"timed out waiting for PointCloud2 on {topic}")


def _lookup_base_camera(base_frame: str, camera_frame: str, timeout_sec: float) -> str:
    import rclpy  # type: ignore
    from tf2_ros import Buffer, TransformListener  # type: ignore

    rclpy.init(args=None)
    node = rclpy.create_node("verify_hand_eye_tf")
    buffer = Buffer()
    TransformListener(buffer, node)
    try:
        transform = _wait_for_transform(buffer, node, base_frame, camera_frame, timeout_sec)
        return _transform_to_lookup_result(transform, base_frame, camera_frame).format()
    finally:
        node.destroy_node()
        rclpy.shutdown()


def _check_pointcloud_transform(base_frame: str, topic: str, cloud_timeout_sec: float, tf_timeout_sec: float) -> str:
    import rclpy  # type: ignore
    from tf2_ros import Buffer, TransformListener  # type: ignore
    from tf2_sensor_msgs.tf2_sensor_msgs import do_transform_cloud  # type: ignore

    rclpy.init(args=None)
    node = rclpy.create_node("verify_hand_eye_pointcloud_tf")
    buffer = Buffer()
    TransformListener(buffer, node)
    try:
        cloud = _wait_for_pointcloud(node, topic, cloud_timeout_sec)
        source_frame = str(cloud.header.frame_id).strip()
        if not source_frame:
            raise RuntimeError(f"PointCloud2 on {topic} has an empty header.frame_id.")
        transform = _wait_for_transform(buffer, node, base_frame, source_frame, tf_timeout_sec)
        transformed = do_transform_cloud(cloud, transform)
        first = _first_xyz_from_cloud(transformed)
        return (
            f"pointcloud transform ok: {topic} {source_frame} -> {base_frame}, "
            f"first_xyz_m=[{first[0]:.6f}, {first[1]:.6f}, {first[2]:.6f}]"
        )
    finally:
        node.destroy_node()
        rclpy.shutdown()


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        calibration = load_hand_eye_calibration(
            args.config_file,
            require_measured=not args.allow_pending,
        )
        print(
            f"valid hand-eye YAML: {calibration.parent_frame} -> {calibration.child_frame} "
            f"status={calibration.status}"
        )

        if args.lookup_base_camera:
            camera_frame = args.camera_frame or calibration.child_frame
            print(_lookup_base_camera(args.base_frame, camera_frame, args.timeout_sec))
        if args.check_pointcloud_transform:
            print(
                _check_pointcloud_transform(
                    args.base_frame,
                    args.pointcloud_topic,
                    args.pointcloud_timeout_sec,
                    args.timeout_sec,
                )
            )
    except Exception as exc:
        print(f"verify_hand_eye_tf failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
