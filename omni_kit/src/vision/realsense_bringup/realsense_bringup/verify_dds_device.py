from __future__ import annotations

import argparse
import sys
import time

from .config import ConfigError, load_bridge_config
from .network_device import (
    DdsDeviceSession,
    NetworkConnectionError,
    NetworkModuleError,
    load_realsense_module,
)


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(level: str, message: str) -> None:
    print(f"[{_timestamp()}] [verify_dds_device] [{level}] {message}", flush=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Direct RealSense DDS smoke probe against rs-dds-adapter."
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
        "--attempts",
        type=int,
        default=1,
        help="Number of connect/start/wait_for_frames attempts to run.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_known_args(argv)[0]
    if args.attempts <= 0:
        _log("ERROR", "--attempts must be > 0")
        return 2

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
        "Probing RealSense DDS domain "
        f"{bridge_config.dds.domain_id} with {args.attempts} attempt(s)",
    )

    failures = 0
    for attempt in range(1, args.attempts + 1):
        session = None
        try:
            _log("INFO", f"attempt {attempt}/{args.attempts}: connecting")
            session = DdsDeviceSession.connect(bridge_config, rs_module)
            _log("INFO", f"attempt {attempt}/{args.attempts}: wait_for_frames() succeeded")
        except NetworkConnectionError as exc:
            failures += 1
            _log("ERROR", f"attempt {attempt}/{args.attempts} failed: {exc}")
        finally:
            if session is not None:
                session.close()

    if failures:
        _log("ERROR", f"DDS probe failed: ok={args.attempts - failures} fail={failures}")
        return 10

    _log("INFO", f"DDS probe succeeded: ok={args.attempts} fail=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
