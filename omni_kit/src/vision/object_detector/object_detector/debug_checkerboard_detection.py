from __future__ import annotations

import argparse
import sys
from pathlib import Path

from object_detector.checkerboard import CheckerboardSpec, write_checkerboard_debug_image


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Write an annotated OpenCV checkerboard detection debug image."
    )
    parser.add_argument("image_path", help="Input image path.")
    parser.add_argument(
        "--output",
        help="Output debug PNG path. Defaults to <input_stem>_checkerboard_debug.png next to the input.",
    )
    parser.add_argument(
        "--checkerboard-inner-corners",
        nargs=2,
        type=int,
        metavar=("COLS", "ROWS"),
        default=CheckerboardSpec.default().pattern_size,
        help="Expected checkerboard inner-corner count.",
    )
    parser.add_argument(
        "--checkerboard-square-size-m",
        type=float,
        default=CheckerboardSpec.default().square_size_m,
        help="Checkerboard square size in meters. Only recorded in the spec; detection uses corner count.",
    )
    parser.add_argument(
        "--no-try-swapped",
        action="store_true",
        help="Do not also try ROWS x COLS as a diagnostic.",
    )
    return parser


def _default_output_path(image_path: Path) -> Path:
    return image_path.with_name(f"{image_path.stem}_checkerboard_debug.png")


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        image_path = Path(args.image_path)
        output_path = Path(args.output) if args.output else _default_output_path(image_path)
        spec = CheckerboardSpec(
            columns=int(args.checkerboard_inner_corners[0]),
            rows=int(args.checkerboard_inner_corners[1]),
            square_size_m=float(args.checkerboard_square_size_m),
        )
        result = write_checkerboard_debug_image(
            image_path,
            output_path,
            spec,
            try_swapped=not args.no_try_swapped,
        )
        print(f"debug image: {result['debug_image_path']}")
        for attempt in result["attempts"]:
            status = "found" if attempt["found"] else "not_found"
            print(
                f"{status}: method={attempt['method']} "
                f"inner_corners={attempt['inner_corners']} "
                f"corner_count={attempt['corner_count']}"
            )
    except Exception as exc:
        print(f"debug_checkerboard_detection failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
