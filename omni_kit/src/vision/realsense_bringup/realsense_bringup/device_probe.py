from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess
from typing import Iterable


class ProbeError(RuntimeError):
    """Raised when the connected RealSense devices cannot satisfy bridge constraints."""


@dataclass(frozen=True)
class RealSenseDevice:
    name: str
    serial_no: str
    usb_type_descriptor: str
    product_line: str = ""
    firmware_version: str = ""


_FIELD_PATTERNS = {
    "name": (
        re.compile(r"^(?:Device Name|Name)\s*:\s*(?P<value>.+)$", re.IGNORECASE),
    ),
    "serial_no": (
        re.compile(r"^(?:Serial Number|Serial No\.?|S\/N)\s*:\s*(?P<value>.+)$", re.IGNORECASE),
    ),
    "usb_type_descriptor": (
        re.compile(r"^USB Type Descriptor\s*:\s*(?P<value>.+)$", re.IGNORECASE),
    ),
    "product_line": (
        re.compile(r"^(?:Product Line|Product Family)\s*:\s*(?P<value>.+)$", re.IGNORECASE),
    ),
    "firmware_version": (
        re.compile(r"^Firmware Version\s*:\s*(?P<value>.+)$", re.IGNORECASE),
    ),
}


def parse_enumerate_output(text: str) -> list[RealSenseDevice]:
    devices: list[RealSenseDevice] = []
    current: dict[str, str] = {}

    def commit() -> None:
        if not current:
            return
        if "name" not in current:
            current.clear()
            return
        devices.append(
            RealSenseDevice(
                name=current.get("name", ""),
                serial_no=current.get("serial_no", ""),
                usb_type_descriptor=current.get("usb_type_descriptor", ""),
                product_line=current.get("product_line", ""),
                firmware_version=current.get("firmware_version", ""),
            )
        )
        current.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        matched_field = None
        matched_value = None
        for field_name, patterns in _FIELD_PATTERNS.items():
            for pattern in patterns:
                match = pattern.match(line)
                if match:
                    matched_field = field_name
                    matched_value = match.group("value").strip()
                    break
            if matched_field is not None:
                break

        if matched_field is None:
            continue

        if matched_field == "name" and "name" in current:
            commit()

        current[matched_field] = matched_value or ""

    commit()
    return devices


def is_usb3_descriptor(descriptor: str) -> bool:
    normalized = descriptor.strip().lower()
    if not normalized:
        return False
    if normalized.startswith("3"):
        return True
    return "super speed" in normalized or "superspeed" in normalized


def summarize_devices(devices: Iterable[RealSenseDevice]) -> str:
    return ", ".join(
        f"{device.name} serial={device.serial_no or 'unknown'} "
        f"usb={device.usb_type_descriptor or 'unknown'} "
        f"fw={device.firmware_version or 'unknown'}"
        for device in devices
    )


def _firmware_tuple(version: str) -> tuple[int, ...] | None:
    parts = version.strip().split(".")
    if not parts or any(not part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def firmware_matches(actual: str, expected: str) -> bool:
    actual_tuple = _firmware_tuple(actual)
    expected_tuple = _firmware_tuple(expected)
    if actual_tuple is not None and expected_tuple is not None:
        return actual_tuple == expected_tuple
    return actual.strip() == expected.strip()


def select_bridge_device(
    devices: list[RealSenseDevice],
    *,
    camera_model: str,
    serial_no: str,
    firmware_version: str = "",
) -> RealSenseDevice:
    if not devices:
        raise ProbeError("No RealSense devices detected by rs-enumerate-devices.")

    model_matches = [
        device for device in devices if camera_model.lower() in device.name.lower()
    ]
    if not model_matches:
        raise ProbeError(
            f"No {camera_model.upper()} device detected. Enumerated: {summarize_devices(devices)}"
        )

    if len(devices) != 1:
        raise ProbeError(
            "rs-dds-adapter publishes every local RealSense camera, so the Jetson bridge "
            "supports exactly one connected RealSense device. "
            f"Enumerated: {summarize_devices(devices)}"
        )

    device = model_matches[0]
    if serial_no and device.serial_no != serial_no:
        raise ProbeError(
            f"Configured serial_no={serial_no} does not match detected serial {device.serial_no}."
        )
    if not is_usb3_descriptor(device.usb_type_descriptor):
        raise ProbeError(
            f"{device.name} is not on a USB 3.x link. "
            f"USB Type Descriptor={device.usb_type_descriptor or 'unknown'}."
        )
    if firmware_version and not firmware_matches(device.firmware_version, firmware_version):
        raise ProbeError(
            f"{device.name} firmware {device.firmware_version or 'unknown'} does not match "
            f"required {firmware_version}. Update D400 firmware before starting DDS adapter."
        )
    return device


def enumerate_devices(binary: str, timeout_s: float = 10.0) -> list[RealSenseDevice]:
    try:
        result = subprocess.run(
            [binary],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ProbeError(f"Enumerator binary not found: {binary}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(
            f"{binary} timed out after {timeout_s:.1f}s while probing RealSense devices."
        ) from exc

    combined_output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if result.returncode != 0:
        raise ProbeError(
            f"{binary} exited with code {result.returncode}. Output:\n{combined_output}"
        )

    devices = parse_enumerate_output(combined_output)
    if not devices:
        raise ProbeError(
            f"{binary} returned no parseable devices. Output:\n{combined_output}"
        )
    return devices
