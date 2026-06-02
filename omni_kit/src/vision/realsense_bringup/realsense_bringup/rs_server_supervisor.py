from __future__ import annotations

import sys
import time


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(level: str, message: str) -> None:
    print(f"[{_timestamp()}] [rs_server_supervisor] [{level}] {message}", flush=True)


def main(argv: list[str] | None = None) -> int:
    _log(
        "ERROR",
        "legacy rs-server supervisor is disabled. Use rs_dds_adapter_supervisor "
        "and realsense-dds-adapter.service instead.",
    )
    return 3


if __name__ == "__main__":
    sys.exit(main())
