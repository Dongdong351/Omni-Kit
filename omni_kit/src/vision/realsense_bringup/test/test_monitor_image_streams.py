from __future__ import annotations

from realsense_bringup.config import (
    ClientConfig,
    ColorizerConfig,
    DepthConfig,
    FrameIdsConfig,
    PointCloudConfig,
    StreamConfig,
)
from realsense_bringup.monitor_image_streams import (
    ImageStreamStats,
    format_snapshot,
    format_snapshots,
    image_topic_specs,
)


def _client_config(colorizer_enabled: bool = True) -> ClientConfig:
    return ClientConfig(
        namespace="camera",
        connect_timeout_s=15.0,
        retry_interval_s=2.0,
        qos_profile="sensor_data",
        color=StreamConfig(width=1280, height=720, fps=30),
        depth=DepthConfig(
            width=1280,
            height=720,
            fps=30,
            colorizer=ColorizerConfig(enable=colorizer_enabled),
        ),
        frame_ids=FrameIdsConfig(
            color="camera_color_optical_frame",
            depth="camera_depth_optical_frame",
            pointcloud="camera_color_optical_frame",
        ),
        pointcloud=PointCloudConfig(enable=True, max_hz=10.0),
    )


def test_image_topic_specs_include_colorized_depth_when_enabled():
    specs = image_topic_specs(_client_config(colorizer_enabled=True))

    assert [spec.label for spec in specs] == ["color", "depth_raw", "depth_colorized"]
    assert [spec.topic for spec in specs] == [
        "/camera/color/image_raw",
        "/camera/depth/image_rect_raw",
        "/camera/depth/image_colorized",
    ]


def test_image_topic_specs_skip_colorized_depth_when_disabled():
    specs = image_topic_specs(_client_config(colorizer_enabled=False))

    assert [spec.label for spec in specs] == ["color", "depth_raw"]


def test_image_stream_stats_reports_recent_resolution_encoding_and_fps():
    stats = ImageStreamStats("color", window_s=5.0)
    for timestamp_s in (0.0, 1.0, 2.0, 6.0):
        stats.record(timestamp_s, width=1280, height=720, encoding="rgb8")

    snapshot = stats.snapshot(now_s=6.0)

    assert snapshot.width == 1280
    assert snapshot.height == 720
    assert snapshot.encoding == "rgb8"
    assert snapshot.frames == 3
    assert snapshot.fps == 0.6
    assert format_snapshot(snapshot) == "color=1280x720 rgb8 0.6Hz"


def test_image_stream_stats_reports_no_frames_yet():
    stats = ImageStreamStats("depth_raw", window_s=5.0)

    snapshot = stats.snapshot(now_s=10.0)

    assert snapshot.frames == 0
    assert snapshot.fps == 0.0
    assert format_snapshot(snapshot) == "depth_raw=no frames yet"


def test_format_snapshots_joins_stream_statuses():
    color = ImageStreamStats("color", window_s=5.0)
    depth = ImageStreamStats("depth_raw", window_s=5.0)
    color.record(1.0, width=1280, height=720, encoding="rgb8")

    formatted = format_snapshots([
        color.snapshot(now_s=1.0),
        depth.snapshot(now_s=1.0),
    ])

    assert formatted == "color=1280x720 rgb8 0.2Hz depth_raw=no frames yet"
