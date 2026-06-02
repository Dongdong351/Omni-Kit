from __future__ import annotations

import argparse
import shlex
import signal
import subprocess
import sys
import time

from .config import ConfigError, load_bridge_config
from .device_probe import ProbeError, enumerate_devices, select_bridge_device


_STOP_REQUESTED = False


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(level: str, message: str) -> None:
    print(f"[{_timestamp()}] [realsense_dds] [{level}] {message}", flush=True)


def _request_stop(signum: int, _frame: object) -> None:
    global _STOP_REQUESTED
    _STOP_REQUESTED = True
    _log("INFO", f"Received signal {signum}; stopping supervisor.")


def _install_signal_handlers() -> None:
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preflight and supervise rs-dds-adapter for a D415-on-Jetson bridge."
    )
    parser.add_argument(
        "--config-file",
        default="",
        help=(
            "Optional bridge config path. Empty uses REALSENSE_BRIDGE_CONFIG or "
            "omni_kit/config/network/realsense_bridge.yaml."
        ),
    )
    return parser


def _probe_target(config) -> None:
    devices = enumerate_devices(config.server.enumerate_binary)
    device = select_bridge_device(
        devices,
        camera_model=config.camera.model,
        serial_no=config.camera.serial_no,
        firmware_version=config.camera.firmware_version,
    )
    _log(
        "INFO",
        "Preflight passed for "
        f"{device.name} serial={device.serial_no or 'unknown'} "
        f"usb={device.usb_type_descriptor or 'unknown'} "
        f"fw={device.firmware_version or 'unknown'}",
    )


def _adapter_command(config) -> list[str]:
    return [
        config.server.adapter_binary,
        "--domain-id",
        str(config.dds.domain_id),
    ]


def _run_adapter(command: list[str]) -> int:
    try:
        process = subprocess.Popen(command)
    except FileNotFoundError as exc:
        raise RuntimeError(f"rs-dds-adapter binary not found: {command[0]}") from exc

    while True:
        if _STOP_REQUESTED:
            _log("INFO", "Terminating rs-dds-adapter child process.")
            process.terminate()
            try:
                return process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _log("WARN", "rs-dds-adapter did not exit after SIGTERM; killing it.")
                process.kill()
                return process.wait(timeout=5)

        return_code = process.poll()
        if return_code is not None:
            return return_code
        time.sleep(1.0)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_known_args(argv)[0]
    _install_signal_handlers()

    try:
        config = load_bridge_config(args.config_file)
    except ConfigError as exc:
        _log("ERROR", str(exc))
        return 2

    _log("INFO", f"Loaded bridge config: {config.path}")
    _log(
        "INFO",
        "Expecting a single D415 USB device on Jetson "
        f"{config.edge_device.ethernet_interface} / {config.edge_device.ip_cidr} "
        f"and DDS domain {config.dds.domain_id}",
    )

    while not _STOP_REQUESTED:
        try:
            _probe_target(config)
            command = _adapter_command(config)
            _log("INFO", f"Starting rs-dds-adapter via {shlex.join(command)}.")
            return_code = _run_adapter(command)
        except (ProbeError, RuntimeError) as exc:
            _log("ERROR", str(exc))
            return_code = None

        if _STOP_REQUESTED:
            break

        if return_code is not None:
            _log("WARN", f"rs-dds-adapter exited with code {return_code}; restarting after delay.")
        _log("INFO", f"Sleeping {config.server.respawn_delay_s:.1f}s before retry.")
        time.sleep(config.server.respawn_delay_s)

    _log("INFO", "Supervisor stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
