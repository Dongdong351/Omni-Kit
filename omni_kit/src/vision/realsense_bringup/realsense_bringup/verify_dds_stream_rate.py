from __future__ import annotations

import argparse
import sys
import time

from .config import ConfigError, load_bridge_config
from .network_device import (
    DdsDeviceSession,
    FrameReadError,
    NetworkConnectionError,
    NetworkModuleError,
    load_realsense_module,
)


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(level: str, message: str) -> None:
    print(f"[{_timestamp()}] [verify_dds_stream_rate] [{level}] {message}", flush=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure direct RealSense DDS frameset rate before ROS republishing."
    )
    parser.add_argument(
        "--config-file",
        default="",
        help=(
            "Optional bridge config path. Empty uses REALSENSE_BRIDGE_CONFIG or "
            "omni_kit/config/network/realsense_bridge.yaml."
        ),
    )
    parser.add_argument(
        "--duration-s",
        "--duration",
        dest="duration_s",
        type=float,
        default=30.0,
        help="Measurement duration after warmup.",
    )
    parser.add_argument(
        "--warmup-s",
        type=float,
        default=2.0,
        help="Warmup time before counting frames.",
    )
    parser.add_argument(
        "--min-fps",
        type=float,
        default=25.0,
        help="Fail if measured frameset FPS is below this value.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=2000,
        help="Per-frame wait_for_frames timeout.",
    )
    parser.add_argument(
        "--log-interval-s",
        type=float,
        default=5.0,
        help="Progress log interval during measurement.",
    )
    return parser


def _validate_args(args: argparse.Namespace) -> int:
    if args.duration_s <= 0:
        _log("ERROR", "--duration-s must be > 0")
        return 2
    if args.warmup_s < 0:
        _log("ERROR", "--warmup-s must be >= 0")
        return 2
    if args.min_fps < 0:
        _log("ERROR", "--min-fps must be >= 0")
        return 2
    if args.timeout_ms <= 0:
        _log("ERROR", "--timeout-ms must be > 0")
        return 2
    if args.log_interval_s <= 0:
        _log("ERROR", "--log-interval-s must be > 0")
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    arg_status = _validate_args(args)
    if arg_status:
        return arg_status

    try:
        bridge_config = load_bridge_config(args.config_file)
    except ConfigError as exc:
        _log("ERROR", str(exc))
        return 2

    try:
        rs_module = load_realsense_module()
    except NetworkModuleError as exc:
        _log("ERROR", str(exc))
        return 3

    _log("INFO", f"Loaded bridge config: {bridge_config.path}")
    _log(
        "INFO",
        "Measuring DDS framesets for "
        f"{bridge_config.client.color.width}x{bridge_config.client.color.height}@"
        f"{bridge_config.client.color.fps} on domain {bridge_config.dds.domain_id}",
    )

    session = None
    try:
        session = DdsDeviceSession.connect(bridge_config, rs_module)
        warmup_deadline = time.monotonic() + args.warmup_s
        while time.monotonic() < warmup_deadline:
            session.wait_for_frames(args.timeout_ms)

        count = 0
        first_logged = False
        start = time.monotonic()
        deadline = start + args.duration_s
        last_log_time = start
        last_log_count = 0
        next_log_time = start + args.log_interval_s

        while time.monotonic() < deadline:
            bundle = session.wait_for_frames(args.timeout_ms)
            count += 1
            if not first_logged:
                _log(
                    "INFO",
                    "First frameset: "
                    f"color={bundle.color_image.shape[1]}x{bundle.color_image.shape[0]} "
                    f"depth={bundle.depth_image.shape[1]}x{bundle.depth_image.shape[0]}",
                )
                first_logged = True

            now = time.monotonic()
            if now >= next_log_time:
                interval = max(now - last_log_time, 1e-9)
                interval_fps = (count - last_log_count) / interval
                _log("INFO", f"progress: framesets={count} interval_fps={interval_fps:.2f}")
                last_log_time = now
                last_log_count = count
                next_log_time = now + args.log_interval_s

        elapsed = max(time.monotonic() - start, 1e-9)
        fps = count / elapsed
        _log("INFO", f"result: framesets={count} elapsed_s={elapsed:.2f} fps={fps:.2f}")
        if fps < args.min_fps:
            _log("ERROR", f"DDS stream rate below target: fps={fps:.2f} min_fps={args.min_fps:.2f}")
            return 20
        _log("INFO", "DDS stream rate target met")
        return 0
    except (NetworkConnectionError, FrameReadError) as exc:
        _log("ERROR", f"DDS stream rate probe failed: {exc}")
        return 10
    finally:
        if session is not None:
            session.close()


if __name__ == "__main__":
    sys.exit(main())
