from __future__ import annotations

import argparse
import sys
from pathlib import Path

from object_detector.calibration_io import measured_calibration_dict, write_yaml_file
from object_detector.hand_eye_calibration import (
    HAND_EYE_METHODS,
    load_samples,
    resolved_samples_to_dict,
    sample_quality_report,
    solve_hand_eye,
    target_pose_statistics,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Solve wrist-mounted RealSense hand-eye calibration from UR5 FK and target observations."
    )
    parser.add_argument("--samples-file", required=True, help="YAML file containing calibration samples.")
    parser.add_argument("--output-file", required=True, help="Output YAML for tool0 -> camera_color_optical_frame.")
    parser.add_argument(
        "--resolved-samples-output",
        help="Optional YAML output containing resolved T_base_tool0 and T_camera_target per sample.",
    )
    parser.add_argument(
        "--method",
        default="TSAI",
        choices=sorted(HAND_EYE_METHODS),
        help="OpenCV calibrateHandEye method.",
    )
    parser.add_argument("--parent-frame", default="tool0")
    parser.add_argument("--child-frame", default="camera_color_optical_frame")
    parser.add_argument(
        "--checkerboard-inner-corners",
        nargs=2,
        type=int,
        metavar=("COLS", "ROWS"),
        help="Override checkerboard inner-corner count for checkerboard image samples.",
    )
    parser.add_argument(
        "--checkerboard-square-size-m",
        type=float,
        help="Override checkerboard square size in meters for checkerboard image samples.",
    )
    return parser


def checkerboard_override_from_args(args: argparse.Namespace) -> dict[str, object] | None:
    override: dict[str, object] = {}
    if args.checkerboard_inner_corners is not None:
        override["inner_corners"] = list(args.checkerboard_inner_corners)
    if args.checkerboard_square_size_m is not None:
        override["square_size_m"] = args.checkerboard_square_size_m
    return override or None


def _format_float(value: object, precision: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.{precision}f}"


def print_quality_report(quality: dict[str, object], samples: list[dict[str, object]]) -> None:
    print(
        "target spread: "
        f"{float(quality.get('target_translation_rms_m', 0.0)):.6f} m rms, "
        f"{float(quality.get('target_translation_max_m', 0.0)):.6f} m max, "
        f"{float(quality.get('target_rotation_rms_deg', 0.0)):.4f} deg rms, "
        f"{float(quality.get('target_rotation_max_deg', 0.0)):.4f} deg max"
    )
    if "reprojection_error_rms_px" in quality:
        print(
            "reprojection error: "
            f"{float(quality['reprojection_error_rms_px']):.3f} px rms, "
            f"{float(quality.get('reprojection_error_max_px', 0.0)):.3f} px max"
        )
    if samples:
        print("sample quality:")
        for item in samples:
            reasons = item.get("outlier_reasons") or []
            status = "ok" if not reasons else "OUTLIER:" + ",".join(str(reason) for reason in reasons)
            print(
                "  "
                f"{item['id']}: "
                f"reproj={_format_float(item.get('reprojection_error_px'), 3)} px, "
                f"target_trans_dev={_format_float(item.get('target_translation_deviation_m'), 6)} m, "
                f"target_rot_dev={_format_float(item.get('target_rotation_deviation_deg'), 4)} deg, "
                f"{status}"
            )


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        samples = load_samples(
            args.samples_file,
            checkerboard_override=checkerboard_override_from_args(args),
        )
        if len(samples) < 10:
            print(
                f"warning: {len(samples)} samples provided; 10-20 diverse samples are recommended.",
                file=sys.stderr,
            )

        tool0_to_camera = solve_hand_eye(samples, method=args.method)
        quality = target_pose_statistics(samples, tool0_to_camera)
        per_sample_quality = sample_quality_report(samples, tool0_to_camera)
        quality["samples"] = per_sample_quality
        output = measured_calibration_dict(
            tool0_to_camera,
            parent_frame=args.parent_frame,
            child_frame=args.child_frame,
            metadata={
                "solver": {
                    "method": args.method,
                    "sample_count": len(samples),
                    "samples_file": str(Path(args.samples_file)),
                },
                "quality": quality,
            },
        )
        write_yaml_file(args.output_file, output)

        if args.resolved_samples_output:
            write_yaml_file(args.resolved_samples_output, resolved_samples_to_dict(samples))

        transform = output["hand_eye_calibration"]
        print(f"wrote measured hand-eye calibration: {args.output_file}")
        print(f"parent_frame: {transform['parent_frame']}")
        print(f"child_frame: {transform['child_frame']}")
        print(f"translation_m: {transform['translation_m']}")
        print(f"rotation_xyzw: {transform['rotation_xyzw']}")
        print_quality_report(quality, per_sample_quality)
    except Exception as exc:
        print(f"solve_hand_eye_calibration failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
