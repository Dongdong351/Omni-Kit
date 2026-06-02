from __future__ import annotations

from pathlib import Path
import tempfile
import textwrap

from realsense_bringup.config import load_bridge_config
from realsense_bringup.rs_dds_adapter_supervisor import _adapter_command


def _write_config(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
    handle.write(textwrap.dedent(text).strip() + "\n")
    handle.close()
    return Path(handle.name)


def test_adapter_command_uses_configured_dds_domain():
    path = _write_config(
        """
        transport: dds_adapter
        edge_device:
          model: jetson_orin_nano
          ethernet_interface: enP8p1s0
          ip_cidr: 192.168.1.140/24
          gateway: 0.0.0.0
        camera:
          model: d415
          serial_no: ""
          firmware_version: "5.17.0.10"
        dds:
          domain_id: 42
        server:
          adapter_binary: rs-dds-adapter
          sniffer_binary: rs-dds-sniffer
          enumerate_binary: rs-enumerate-devices
          respawn_delay_s: 5.0
        client:
          namespace: camera
          connect_timeout_s: 15.0
          retry_interval_s: 2.0
          qos_profile: sensor_data
          color:
            width: 848
            height: 480
            fps: 30
          depth:
            width: 848
            height: 480
            fps: 30
          frame_ids:
            color: camera_color_optical_frame
            depth: camera_depth_optical_frame
            pointcloud: camera_color_optical_frame
          pointcloud:
            enable: true
            max_hz: 10.0
        """
    )

    config = load_bridge_config(path)
    assert _adapter_command(config) == ["rs-dds-adapter", "--domain-id", "42"]
