from __future__ import annotations

import importlib

import numpy as np
import pytest

from realsense_bringup.config import (
    BridgeConfig,
    CameraConfig,
    ClientConfig,
    ColorizerConfig,
    DdsConfig,
    DepthConfig,
    EdgeDeviceConfig,
    FrameIdsConfig,
    PointCloudConfig,
    ServerConfig,
    StreamConfig,
)
from realsense_bringup.network_device import (
    NetworkModuleError,
    _colorize_depth_frame,
    _frame_extrinsics_from_rs,
    _try_depth_to_color_extrinsics,
    dds_context_settings,
    load_realsense_module,
    pack_rgb_u32,
)


def test_pack_rgb_u32_packs_rgb_bytes_in_big_endian_order():
    rgb = np.array(
        [
            [255, 0, 0],
            [0, 255, 0],
            [0, 0, 255],
            [1, 2, 3],
        ],
        dtype=np.uint8,
    )

    packed = pack_rgb_u32(rgb)

    assert packed.tolist() == [0xFF0000, 0x00FF00, 0x0000FF, 0x010203]


def test_load_realsense_module_requires_pyrealsense2(monkeypatch: pytest.MonkeyPatch):
    real_import_module = importlib.import_module

    def fake_import_module(name: str):
        if name == "pyrealsense2":
            raise ImportError("missing")
        return real_import_module(name)

    monkeypatch.setattr(importlib, "import_module", fake_import_module)

    with pytest.raises(NetworkModuleError, match="pyrealsense2 is not installed"):
        load_realsense_module()


def test_dds_context_settings_enable_domain():
    settings = dds_context_settings(DdsConfig(domain_id=7))

    assert '"enabled": true' in settings
    assert '"domain": 7' in settings


def test_dds_context_settings_uses_configured_interface_whitelist():
    settings = dds_context_settings(
        DdsConfig(domain_id=7, interface_whitelist=("192.168.1.130",))
    )

    assert '"whitelist": ["192.168.1.130"]' in settings
    assert '"send-buffer-size": 16777216' in settings


def test_dds_context_settings_derives_client_interface_whitelist(monkeypatch: pytest.MonkeyPatch):
    bridge_config = BridgeConfig(
        path="test.yaml",
        transport="dds_adapter",
        edge_device=EdgeDeviceConfig(
            model="jetson_orin_nano",
            ethernet_interface="enP8p1s0",
            ip_cidr="192.168.1.140/24",
            gateway="0.0.0.0",
        ),
        camera=CameraConfig(model="d415", serial_no="", firmware_version="5.17.0.10"),
        dds=DdsConfig(domain_id=7),
        server=ServerConfig(
            adapter_binary="rs-dds-adapter",
            sniffer_binary="rs-dds-sniffer",
            enumerate_binary="rs-enumerate-devices",
            respawn_delay_s=5.0,
        ),
        client=ClientConfig(
            namespace="camera",
            connect_timeout_s=15.0,
            retry_interval_s=2.0,
            qos_profile="sensor_data",
            color=StreamConfig(width=848, height=480, fps=30),
            depth=DepthConfig(
                width=848,
                height=480,
                fps=30,
                colorizer=ColorizerConfig(enable=True),
            ),
            frame_ids=FrameIdsConfig(
                color="camera_color_optical_frame",
                depth="camera_depth_optical_frame",
                pointcloud="camera_color_optical_frame",
            ),
            pointcloud=PointCloudConfig(enable=True, max_hz=5.0),
        ),
    )

    monkeypatch.setattr(
        "realsense_bringup.network_device._route_local_ip",
        lambda remote_ip: "192.168.1.130",
    )

    settings = dds_context_settings(bridge_config)

    assert '"whitelist": ["192.168.1.130"]' in settings


def test_colorize_depth_frame_returns_rgb_copy():
    expected = np.array([[[1, 2, 3], [4, 5, 6]]], dtype=np.uint8)

    class FakeColorizedFrame:
        def get_data(self):
            return expected

    class FakeColorizer:
        def colorize(self, depth_frame):
            assert depth_frame == "depth-frame"
            return FakeColorizedFrame()

    colorized = _colorize_depth_frame("depth-frame", FakeColorizer())

    assert np.array_equal(colorized, expected)
    assert colorized is not expected


def test_frame_extrinsics_from_rs_copies_rotation_and_translation():
    class FakeExtrinsics:
        rotation = [1, 0, 0, 0, 1, 0, 0, 0, 1]
        translation = [0.01, 0.02, 0.03]

    extrinsics = _frame_extrinsics_from_rs(FakeExtrinsics())

    assert extrinsics.rotation == (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
    assert extrinsics.translation == (0.01, 0.02, 0.03)


def test_try_depth_to_color_extrinsics_reads_from_depth_profile_to_color_profile():
    class FakeRsExtrinsics:
        rotation = [1, 0, 0, 0, 1, 0, 0, 0, 1]
        translation = [0.01, 0.02, 0.03]

    class FakeVideoProfile:
        def __init__(self, name: str):
            self.name = name
            self.target = None

        def get_extrinsics_to(self, target):
            self.target = target
            return FakeRsExtrinsics()

    class FakeProfile:
        def __init__(self, video_profile):
            self._video_profile = video_profile

        def as_video_stream_profile(self):
            return self._video_profile

    class FakeFrame:
        def __init__(self, video_profile):
            self.profile = FakeProfile(video_profile)

    depth_profile = FakeVideoProfile("depth")
    color_profile = FakeVideoProfile("color")

    extrinsics = _try_depth_to_color_extrinsics(
        FakeFrame(depth_profile),
        FakeFrame(color_profile),
    )

    assert extrinsics is not None
    assert extrinsics.translation == (0.01, 0.02, 0.03)
    assert depth_profile.target is color_profile


def test_try_depth_to_color_extrinsics_returns_none_when_profile_lookup_fails():
    class FailingVideoProfile:
        def get_extrinsics_to(self, target):
            raise RuntimeError("extrinsics unavailable")

    class FakeProfile:
        def as_video_stream_profile(self):
            return FailingVideoProfile()

    class FakeFrame:
        profile = FakeProfile()

    assert _try_depth_to_color_extrinsics(FakeFrame(), FakeFrame()) is None
