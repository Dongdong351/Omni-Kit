from __future__ import annotations

import argparse
import select
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from object_detector.calibration_io import read_yaml_file, write_yaml_file
from object_detector.capture_hand_eye_sample import (
    _image_msg_to_cv_image,
    append_sample_to_mapping,
    camera_info_to_intrinsics_dict,
)
from object_detector.checkerboard import (
    CheckerboardSpec,
    estimate_checkerboard_pose,
    parse_camera_intrinsics,
    write_checkerboard_debug_image,
)
from object_detector.ur5_kinematics import ordered_joint_positions_from_names


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Interactively capture multiple hand-eye calibration samples while the operator moves the "
            "robot manually in freedrive."
        )
    )
    parser.add_argument(
        "--samples-file",
        help=(
            "Output samples YAML. Defaults to private/hand_eye/<session-id>/hand_eye_samples.yaml "
            "under the current directory."
        ),
    )
    parser.add_argument("--session-id", help="Session directory name when --samples-file is omitted.")
    parser.add_argument("--image-dir", default="images", help="Image directory relative to samples-file.")
    parser.add_argument("--sample-prefix", default="sample", help="Prefix for generated sample ids.")
    parser.add_argument("--sample-id-width", type=int, default=2, help="Zero padding width for generated sample ids.")
    parser.add_argument("--start-index", type=int, default=1, help="First generated sample index.")
    parser.add_argument("--joint-states-topic", default="/joint_states")
    parser.add_argument("--image-topic", default="/camera/color/image_raw")
    parser.add_argument("--camera-info-topic", default="/camera/color/camera_info")
    parser.add_argument("--timeout-sec", type=float, default=5.0, help="Initial wait timeout for required ROS topics.")
    parser.add_argument("--max-stale-sec", type=float, default=1.0, help="Maximum accepted age of latest ROS data.")
    parser.add_argument(
        "--settle-sec",
        type=float,
        default=0.5,
        help="Delay after the capture key so motion can settle before reading the latest ROS sample.",
    )
    parser.add_argument(
        "--reject-on-checkerboard-failure",
        action="store_true",
        help="Reject a capture instead of saving YAML when checkerboard detection fails.",
    )
    parser.add_argument(
        "--skip-checkerboard-check",
        action="store_true",
        help="Save samples without running the immediate checkerboard visibility check.",
    )
    parser.add_argument(
        "--checkerboard-debug-dir",
        help=(
            "Optional directory relative to samples-file where annotated checkerboard debug PNGs are "
            "written. This is useful with --reject-on-checkerboard-failure because rejected sample "
            "images are deleted."
        ),
    )
    parser.add_argument(
        "--checkerboard-inner-corners",
        nargs=2,
        type=int,
        metavar=("COLS", "ROWS"),
        help="Checkerboard inner-corner count for the immediate capture check.",
    )
    parser.add_argument(
        "--checkerboard-square-size-m",
        type=float,
        help="Checkerboard square size in meters for the immediate capture check.",
    )
    return parser


def default_session_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def default_samples_file(session_id: str) -> Path:
    return Path("private") / "hand_eye" / session_id / "hand_eye_samples.yaml"


def _load_samples_mapping(samples_file: Path) -> dict[str, Any]:
    if not samples_file.exists():
        return {}
    data = read_yaml_file(samples_file)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("samples-file must contain a mapping when it already exists.")
    return data


def _existing_sample_ids(data: dict[str, Any]) -> set[str]:
    raw_samples = data.get("samples", [])
    if raw_samples is None:
        return set()
    if not isinstance(raw_samples, list):
        raise ValueError("samples-file root 'samples' must be a list.")
    return {
        str(sample["id"])
        for sample in raw_samples
        if isinstance(sample, dict) and "id" in sample
    }


def next_sample_id(
    data: dict[str, Any],
    *,
    prefix: str = "sample",
    start_index: int = 1,
    width: int = 2,
) -> str:
    if start_index < 0:
        raise ValueError("--start-index must be non-negative.")
    if width < 1:
        raise ValueError("--sample-id-width must be positive.")
    used = _existing_sample_ids(data)
    index = start_index
    while True:
        sample_id = f"{prefix}_{index:0{width}d}"
        if sample_id not in used:
            return sample_id
        index += 1


def checkerboard_spec_from_args(args: argparse.Namespace) -> CheckerboardSpec:
    data: dict[str, Any] = {}
    if args.checkerboard_inner_corners is not None:
        data["inner_corners"] = list(args.checkerboard_inner_corners)
    if args.checkerboard_square_size_m is not None:
        data["square_size_m"] = args.checkerboard_square_size_m
    if not data:
        return CheckerboardSpec.default()
    return CheckerboardSpec.from_mapping(data, base=CheckerboardSpec.default())


class _InteractiveHandEyeSampleCapturer:
    def __init__(self, *, joint_topic: str, image_topic: str, camera_info_topic: str):
        import rclpy  # type: ignore
        from rclpy.node import Node  # type: ignore
        from rclpy.qos import qos_profile_sensor_data  # type: ignore
        from sensor_msgs.msg import CameraInfo, Image, JointState  # type: ignore

        class CapturerNode(Node):
            def __init__(self):
                super().__init__("hand_eye_samples_interactive_capturer")
                self.latest_joints = None
                self.latest_image = None
                self.latest_camera_info = None
                self.latest_joints_received_ns = None
                self.latest_image_received_ns = None
                self.latest_camera_info_received_ns = None
                self.create_subscription(JointState, joint_topic, self._on_joint_state, qos_profile_sensor_data)
                self.create_subscription(Image, image_topic, self._on_image, qos_profile_sensor_data)
                self.create_subscription(CameraInfo, camera_info_topic, self._on_camera_info, qos_profile_sensor_data)

            def _on_joint_state(self, msg):
                try:
                    self.latest_joints = ordered_joint_positions_from_names(msg.name, msg.position)
                    self.latest_joints_received_ns = time.monotonic_ns()
                except ValueError:
                    return

            def _on_image(self, msg):
                self.latest_image = msg
                self.latest_image_received_ns = time.monotonic_ns()

            def _on_camera_info(self, msg):
                self.latest_camera_info = msg
                self.latest_camera_info_received_ns = time.monotonic_ns()

        self._rclpy = rclpy
        self.node = CapturerNode()

    def spin_once(self, timeout_sec: float = 0.1) -> None:
        self._rclpy.spin_once(self.node, timeout_sec=timeout_sec)

    def spin_for(self, duration_sec: float) -> None:
        deadline = time.monotonic() + max(0.0, duration_sec)
        while self._rclpy.ok():
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return
            self.spin_once(timeout_sec=min(0.05, remaining))

    def wait_ready(self, timeout_sec: float) -> None:
        deadline = time.monotonic() + max(0.0, timeout_sec)
        while self._rclpy.ok():
            if self._missing_fields():
                self.spin_once(timeout_sec=0.1)
                if time.monotonic() > deadline:
                    raise TimeoutError(f"timed out waiting for: {', '.join(self._missing_fields())}")
                continue
            return

    def snapshot(self, *, max_stale_sec: float) -> tuple[list[float], Any, Any]:
        stale = self._stale_fields(max_stale_sec=max_stale_sec)
        if stale:
            raise TimeoutError(f"stale ROS data: {', '.join(stale)}")
        return list(self.node.latest_joints), self.node.latest_image, self.node.latest_camera_info

    def close(self) -> None:
        self.node.destroy_node()

    def _missing_fields(self) -> list[str]:
        missing = []
        if self.node.latest_joints is None:
            missing.append("joint_states")
        if self.node.latest_image is None:
            missing.append("color image")
        if self.node.latest_camera_info is None:
            missing.append("camera_info")
        return missing

    def _stale_fields(self, *, max_stale_sec: float) -> list[str]:
        missing = self._missing_fields()
        if missing:
            return missing
        now_ns = time.monotonic_ns()
        max_age_ns = int(max(0.0, max_stale_sec) * 1e9)
        checks = (
            ("joint_states", self.node.latest_joints_received_ns),
            ("color image", self.node.latest_image_received_ns),
            ("camera_info", self.node.latest_camera_info_received_ns),
        )
        stale = []
        for name, received_ns in checks:
            if received_ns is None:
                stale.append(name)
                continue
            age_ns = now_ns - int(received_ns)
            if age_ns > max_age_ns:
                stale.append(f"{name} age={age_ns / 1e9:.2f}s")
        return stale


def _read_command_while_spinning(capturer: _InteractiveHandEyeSampleCapturer) -> str:
    while True:
        capturer.spin_once(timeout_sec=0.1)
        readable, _, _ = select.select([sys.stdin], [], [], 0.0)
        if readable:
            line = sys.stdin.readline()
            if line == "":
                return "q"
            return line.strip().lower()


def _checkerboard_validation(
    image_path: Path,
    camera_info: Any,
    spec: CheckerboardSpec,
) -> dict[str, Any]:
    intrinsics = parse_camera_intrinsics(camera_info_to_intrinsics_dict(camera_info))
    _, reprojection_error_px, corner_count = estimate_checkerboard_pose(image_path, spec, intrinsics)
    return {
        "checkerboard_detected": True,
        "checkerboard_inner_corners": list(spec.pattern_size),
        "checkerboard_square_size_m": spec.square_size_m,
        "corner_count": int(corner_count),
        "reprojection_error_px": float(reprojection_error_px),
    }


def _write_checkerboard_debug(
    *,
    image_path: Path,
    samples_file: Path,
    sample_id: str,
    checkerboard_spec: CheckerboardSpec,
    checkerboard_debug_dir: Path | None,
) -> Path | None:
    if checkerboard_debug_dir is None:
        return None
    if checkerboard_debug_dir.is_absolute():
        raise ValueError("--checkerboard-debug-dir must be relative to --samples-file.")
    debug_path = samples_file.parent / checkerboard_debug_dir / f"{sample_id}_checkerboard_debug.png"
    write_checkerboard_debug_image(image_path, debug_path, checkerboard_spec)
    return debug_path


def _capture_once(
    *,
    capturer: _InteractiveHandEyeSampleCapturer,
    samples_file: Path,
    image_dir: Path,
    sample_prefix: str,
    sample_id_width: int,
    start_index: int,
    max_stale_sec: float,
    settle_sec: float,
    run_checkerboard_check: bool,
    reject_on_checkerboard_failure: bool,
    checkerboard_spec: CheckerboardSpec,
    checkerboard_debug_dir: Path | None,
) -> tuple[str, Path, dict[str, Any] | None]:
    if image_dir.is_absolute():
        raise ValueError("--image-dir must be relative to --samples-file.")

    if settle_sec > 0.0:
        capturer.spin_for(settle_sec)
    joints, image_msg, camera_info = capturer.snapshot(max_stale_sec=max_stale_sec)

    existing = _load_samples_mapping(samples_file)
    sample_id = next_sample_id(
        existing,
        prefix=sample_prefix,
        start_index=start_index,
        width=sample_id_width,
    )
    relative_image_path = image_dir / f"{sample_id}.png"
    absolute_image_path = samples_file.parent / relative_image_path
    absolute_image_path.parent.mkdir(parents=True, exist_ok=True)

    import cv2  # type: ignore

    image = _image_msg_to_cv_image(image_msg)
    if not cv2.imwrite(str(absolute_image_path), image):
        raise RuntimeError(f"failed to write image: {absolute_image_path}")

    target_validation = None
    if run_checkerboard_check:
        try:
            target_validation = _checkerboard_validation(absolute_image_path, camera_info, checkerboard_spec)
            debug_path = _write_checkerboard_debug(
                image_path=absolute_image_path,
                samples_file=samples_file,
                sample_id=sample_id,
                checkerboard_spec=checkerboard_spec,
                checkerboard_debug_dir=checkerboard_debug_dir,
            )
            if debug_path is not None:
                target_validation["checkerboard_debug_image_path"] = debug_path.relative_to(samples_file.parent).as_posix()
        except Exception as exc:
            debug_path = _write_checkerboard_debug(
                image_path=absolute_image_path,
                samples_file=samples_file,
                sample_id=sample_id,
                checkerboard_spec=checkerboard_spec,
                checkerboard_debug_dir=checkerboard_debug_dir,
            )
            if reject_on_checkerboard_failure:
                absolute_image_path.unlink(missing_ok=True)
                message = f"checkerboard validation failed; sample rejected: {exc}"
                if debug_path is not None:
                    message += f"; debug image: {debug_path}"
                raise RuntimeError(message) from exc
            target_validation = {
                "checkerboard_detected": False,
                "checkerboard_inner_corners": list(checkerboard_spec.pattern_size),
                "checkerboard_square_size_m": checkerboard_spec.square_size_m,
                "warning": str(exc),
            }
            if debug_path is not None:
                target_validation["checkerboard_debug_image_path"] = debug_path.relative_to(samples_file.parent).as_posix()

    updated = append_sample_to_mapping(
        existing,
        sample_id=sample_id,
        joint_positions_rad=joints,
        image_path=relative_image_path.as_posix(),
        camera_intrinsics=camera_info_to_intrinsics_dict(camera_info),
        captured_at=datetime.now().astimezone().isoformat(),
        target_validation=target_validation,
    )
    write_yaml_file(samples_file, updated)
    return sample_id, absolute_image_path, target_validation


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        import rclpy  # type: ignore

        session_id = args.session_id or default_session_id()
        samples_file = Path(args.samples_file) if args.samples_file else default_samples_file(session_id)
        image_dir = Path(args.image_dir)
        checkerboard_debug_dir = Path(args.checkerboard_debug_dir) if args.checkerboard_debug_dir else None
        checkerboard_spec = checkerboard_spec_from_args(args)

        rclpy.init(args=None)
        capturer = _InteractiveHandEyeSampleCapturer(
            joint_topic=args.joint_states_topic,
            image_topic=args.image_topic,
            camera_info_topic=args.camera_info_topic,
        )
        try:
            capturer.wait_ready(args.timeout_sec)
            print(f"samples_file: {samples_file}")
            print("Press Enter or 'c' after the robot is stopped; press 'q' to quit.")
            while rclpy.ok():
                print("capture> ", end="", flush=True)
                command = _read_command_while_spinning(capturer)
                if command in {"q", "quit", "exit"}:
                    break
                if command not in {"", "c", "capture"}:
                    print("Use Enter/c to capture, or q to quit.")
                    continue
                try:
                    sample_id, image_path, target_validation = _capture_once(
                        capturer=capturer,
                        samples_file=samples_file,
                        image_dir=image_dir,
                        sample_prefix=args.sample_prefix,
                        sample_id_width=args.sample_id_width,
                        start_index=args.start_index,
                        max_stale_sec=args.max_stale_sec,
                        settle_sec=args.settle_sec,
                        run_checkerboard_check=not args.skip_checkerboard_check,
                        reject_on_checkerboard_failure=args.reject_on_checkerboard_failure,
                        checkerboard_spec=checkerboard_spec,
                        checkerboard_debug_dir=checkerboard_debug_dir,
                    )
                    print(f"captured {sample_id}")
                    print(f"image: {image_path}")
                    if target_validation:
                        if target_validation.get("checkerboard_detected"):
                            print(
                                "checkerboard: "
                                f"{target_validation['corner_count']} corners, "
                                f"{target_validation['reprojection_error_px']:.3f} px rms"
                            )
                        else:
                            print(f"warning: checkerboard not detected: {target_validation.get('warning')}")
                except Exception as exc:
                    print(f"capture rejected: {exc}", file=sys.stderr)
        finally:
            capturer.close()
            rclpy.shutdown()
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"capture_hand_eye_samples_interactive failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
