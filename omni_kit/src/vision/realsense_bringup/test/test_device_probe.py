from __future__ import annotations

import pytest

from realsense_bringup.device_probe import (
    ProbeError,
    firmware_matches,
    is_usb3_descriptor,
    parse_enumerate_output,
    select_bridge_device,
)


SINGLE_D415_OUTPUT = """
Device Name: Intel RealSense D415
Serial Number: 1234567890
Product Line: D400
USB Type Descriptor: 3.2
Firmware Version: 05.17.00.10
"""


MULTI_DEVICE_OUTPUT = """
Device Name: Intel RealSense D415
Serial Number: 1234567890
Product Line: D400
USB Type Descriptor: 3.2
Firmware Version: 05.17.00.10

Device Name: Intel RealSense D435
Serial Number: 9999999999
Product Line: D400
USB Type Descriptor: 3.2
Firmware Version: 05.17.00.10
"""


USB2_D415_OUTPUT = """
Device Name: Intel RealSense D415
Serial Number: 1234567890
Product Line: D400
USB Type Descriptor: 2.1
Firmware Version: 05.17.00.10
"""


def test_parse_enumerate_output_extracts_device_fields():
    devices = parse_enumerate_output(SINGLE_D415_OUTPUT)
    assert len(devices) == 1
    assert devices[0].name == "Intel RealSense D415"
    assert devices[0].serial_no == "1234567890"
    assert devices[0].usb_type_descriptor == "3.2"
    assert devices[0].firmware_version == "05.17.00.10"


def test_select_bridge_device_accepts_single_d415():
    devices = parse_enumerate_output(SINGLE_D415_OUTPUT)
    device = select_bridge_device(devices, camera_model="d415", serial_no="")
    assert device.serial_no == "1234567890"


def test_select_bridge_device_rejects_multiple_realsense_devices():
    devices = parse_enumerate_output(MULTI_DEVICE_OUTPUT)
    with pytest.raises(ProbeError, match="supports exactly one connected RealSense"):
        select_bridge_device(devices, camera_model="d415", serial_no="")


def test_select_bridge_device_rejects_usb2_link():
    devices = parse_enumerate_output(USB2_D415_OUTPUT)
    with pytest.raises(ProbeError, match="USB 3.x"):
        select_bridge_device(devices, camera_model="d415", serial_no="")


def test_select_bridge_device_checks_serial_override():
    devices = parse_enumerate_output(SINGLE_D415_OUTPUT)
    with pytest.raises(ProbeError, match="Configured serial_no"):
        select_bridge_device(devices, camera_model="d415", serial_no="mismatch")


def test_select_bridge_device_checks_firmware_version():
    devices = parse_enumerate_output(SINGLE_D415_OUTPUT)
    with pytest.raises(ProbeError, match="firmware"):
        select_bridge_device(
            devices,
            camera_model="d415",
            serial_no="",
            firmware_version="5.12.14.50",
        )


def test_firmware_matches_ignores_leading_zeroes():
    assert firmware_matches("05.17.00.10", "5.17.0.10")


def test_is_usb3_descriptor_accepts_superspeed():
    assert is_usb3_descriptor("SuperSpeed")
    assert is_usb3_descriptor("3.2")
    assert not is_usb3_descriptor("2.1")
