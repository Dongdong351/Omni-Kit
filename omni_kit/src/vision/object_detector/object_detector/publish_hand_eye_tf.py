from __future__ import annotations

import argparse
import sys
from pathlib import Path

from object_detector.calibration_io import HandEyeCalibration, load_hand_eye_calibration


def default_config_file() -> str:
    try:
        from ament_index_python.packages import get_package_share_directory  # type: ignore

        return str(Path(get_package_share_directory("object_detector")) / "config" / "hand_eye_calibration.yaml")
    except Exception:
        return str(Path(__file__).resolve().parents[1] / "config" / "hand_eye_calibration.yaml")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Publish tool0 -> camera_color_optical_frame on /tf_static.")
    parser.add_argument("--config-file", default=default_config_file(), help="Hand-eye calibration YAML.")
    parser.add_argument(
        "--allow-pending",
        nargs="?",
        const=True,
        default=False,
        type=_parse_bool,
        help="Publish even when status is pending_measurement/placeholder/estimated.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Send the static transform once, wait briefly, then exit.",
    )
    parser.add_argument("--keepalive-sec", type=float, default=0.5, help="Spin duration used with --once.")
    return parser


def _parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"invalid boolean value: {value!r}")


def parse_args(argv: list[str] | None = None) -> tuple[argparse.Namespace, list[str]]:
    parser = build_arg_parser()
    args, ros_args = parser.parse_known_args(argv)
    if ros_args and "--ros-args" not in ros_args:
        parser.error(f"unrecognized arguments: {' '.join(ros_args)}")
    return args, ros_args


def make_transform_stamped(calibration: HandEyeCalibration, node):
    from geometry_msgs.msg import TransformStamped  # type: ignore

    msg = TransformStamped()
    msg.header.stamp = node.get_clock().now().to_msg()
    msg.header.frame_id = calibration.parent_frame
    msg.child_frame_id = calibration.child_frame
    msg.transform.translation.x = calibration.transform.translation[0]
    msg.transform.translation.y = calibration.transform.translation[1]
    msg.transform.translation.z = calibration.transform.translation[2]
    qx, qy, qz, qw = calibration.transform.quaternion_xyzw()
    msg.transform.rotation.x = qx
    msg.transform.rotation.y = qy
    msg.transform.rotation.z = qz
    msg.transform.rotation.w = qw
    return msg


def main(argv: list[str] | None = None) -> int:
    args, ros_args = parse_args(argv)
    node = None
    rclpy = None
    try:
        calibration = load_hand_eye_calibration(
            args.config_file,
            require_measured=not args.allow_pending,
        )

        import rclpy  # type: ignore
        from tf2_ros.static_transform_broadcaster import StaticTransformBroadcaster  # type: ignore

        rclpy.init(args=ros_args or None)
        node = rclpy.create_node("hand_eye_static_tf_publisher")
        broadcaster = StaticTransformBroadcaster(node)
        transform = make_transform_stamped(calibration, node)
        broadcaster.sendTransform(transform)
        node.get_logger().info(
            f"Published static TF {calibration.parent_frame} -> {calibration.child_frame} "
            f"from {args.config_file}"
        )

        if args.once:
            rclpy.spin_once(node, timeout_sec=max(0.0, args.keepalive_sec))
        else:
            rclpy.spin(node)
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"publish_hand_eye_tf failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy is not None and rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
