from __future__ import annotations

import sys
import time


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(level: str, message: str) -> None:
    print(f"[{_timestamp()}] [verify_network_device] [{level}] {message}", flush=True)


def main(argv: list[str] | None = None) -> int:
    _log(
        "ERROR",
        "legacy rs-server/pyrealsense2_net network-device transport is disabled. "
        "Use verify_dds_device with rs-dds-adapter instead.",
    )
    return 3


if __name__ == "__main__":
    sys.exit(main())
