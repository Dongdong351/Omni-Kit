from __future__ import annotations

from pathlib import Path
import tempfile
import textwrap

import pytest

from realsense_bringup.config import ConfigError, load_bridge_config


def _write_config(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
    handle.write(textwrap.dedent(text).strip() + "\n")
    handle.close()
    return Path(handle.name)


def _config_text(*, include_colorizer: bool = True, **overrides: str) -> str:
    payload = {
        "transport": "dds_adapter",
        "camera_model": "d415",
        "firmware_version": "5.17.0.10",
        "dds_domain": "0",
        "adapter_binary": "rs-dds-adapter",
        "sniffer_binary": "rs-dds-sniffer",
        "enumerate_binary": "rs-enumerate-devices",
        "qos_profile": "sensor_data",
        "pointcloud_max_hz": "5.0",
    }
    payload.update(overrides)
    colorizer_block = """
            colorizer:
              enable: true
""" if include_colorizer else ""
    return f"""
        transport: {payload["transport"]}
        edge_device:
          model: jetson_orin_nano
          ethernet_interface: enP8p1s0
          ip_cidr: 192.168.1.140/24
          gateway: 0.0.0.0
        camera:
          model: {payload["camera_model"]}
          serial_no: ""
          firmware_version: "{payload["firmware_version"]}"
        dds:
          domain_id: {payload["dds_domain"]}
          interface_whitelist:
            - 192.168.1.130
        server:
          adapter_binary: {payload["adapter_binary"]}
          sniffer_binary: {payload["sniffer_binary"]}
          enumerate_binary: {payload["enumerate_binary"]}
          respawn_delay_s: 5.0
        client:
          namespace: camera
          connect_timeout_s: 15.0
          retry_interval_s: 2.0
          qos_profile: {payload["qos_profile"]}
          color:
            width: 848
            height: 480
            fps: 30
          depth:
            width: 848
            height: 480
            fps: 30
{colorizer_block.rstrip()}
          frame_ids:
            color: camera_color_optical_frame
            depth: camera_depth_optical_frame
            pointcloud: camera_color_optical_frame
          pointcloud:
            enable: true
            max_hz: {payload["pointcloud_max_hz"]}
        """


def test_load_bridge_config_accepts_d415_dds_defaults():
    config = load_bridge_config(_write_config(_config_text()))

    assert config.transport == "dds_adapter"
    assert config.camera.model == "d415"
    assert config.camera.firmware_version == "5.17.0.10"
    assert config.edge_device.ip_address == "192.168.1.140"
    assert config.dds.domain_id == 0
    assert config.dds.interface_whitelist == ("192.168.1.130",)
    assert config.server.adapter_binary == "rs-dds-adapter"
    assert config.client.namespace == "camera"
    assert config.client.depth.width == 848
    assert config.client.depth.colorizer.enable is True
    assert config.client.pointcloud.enable is True
    assert config.client.pointcloud.max_hz == 5.0


def test_load_bridge_config_defaults_depth_colorizer_disabled_and_pointcloud_enabled():
    path = _write_config(_config_text(include_colorizer=False))

    config = load_bridge_config(path)
    assert config.client.depth.colorizer.enable is False
    assert config.client.pointcloud.enable is True


def test_load_bridge_config_rejects_legacy_transport():
    with pytest.raises(ConfigError, match="transport must be 'dds_adapter'"):
        load_bridge_config(_write_config(_config_text(transport="network_device")))


def test_load_bridge_config_rejects_non_d415_model():
    with pytest.raises(ConfigError, match="camera.model must be 'd415'"):
        load_bridge_config(_write_config(_config_text(camera_model="d435")))


def test_load_bridge_config_rejects_invalid_client_qos():
    with pytest.raises(ConfigError, match="client.qos_profile"):
        load_bridge_config(_write_config(_config_text(qos_profile="invalid")))


def test_load_bridge_config_rejects_invalid_dds_domain():
    with pytest.raises(ConfigError, match="dds.domain_id"):
        load_bridge_config(_write_config(_config_text(dds_domain="233")))


def test_load_bridge_config_rejects_invalid_dds_interface_whitelist():
    text = _config_text().replace("192.168.1.130", "not-an-ip")

    with pytest.raises(ConfigError, match="dds.interface_whitelist"):
        load_bridge_config(_write_config(text))


def test_load_bridge_config_rejects_invalid_pointcloud_rate():
    with pytest.raises(ConfigError, match="client.pointcloud.max_hz"):
        load_bridge_config(_write_config(_config_text(pointcloud_max_hz="0")))
