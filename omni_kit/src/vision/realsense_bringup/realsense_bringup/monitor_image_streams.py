from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
from typing import Deque

from .config import ClientConfig, load_bridge_config


@dataclass(frozen=True)
class ImageTopicSpec:
    label: str
    topic: str


@dataclass(frozen=True)
class ImageStreamSnapshot:
    label: str
    width: int | None
    height: int | None
    encoding: str | None
    fps: float
    frames: int
    window_s: float

    @property
    def has_frames(self) -> bool:
        return self.width is not None and self.height is not None and self.frames > 0


class ImageStreamStats:
    def __init__(self, label: str, window_s: float) -> None:
        self._label = label
        self._window_s = window_s
        self._timestamps: Deque[float] = deque()
        self._width: int | None = None
        self._height: int | None = None
        self._encoding: str | None = None

    def record(self, timestamp_s: float, width: int, height: int, encoding: str) -> None:
        self._timestamps.append(timestamp_s)
        self._width = int(width)
        self._height = int(height)
        self._encoding = str(encoding)
        self._trim(timestamp_s)

    def snapshot(self, now_s: float) -> ImageStreamSnapshot:
        self._trim(now_s)
        frame_count = len(self._timestamps)
        return ImageStreamSnapshot(
            label=self._label,
            width=self._width,
            height=self._height,
            encoding=self._encoding,
            fps=frame_count / self._window_s,
            frames=frame_count,
            window_s=self._window_s,
        )

    def _trim(self, now_s: float) -> None:
        cutoff_s = now_s - self._window_s
        while self._timestamps and self._timestamps[0] < cutoff_s:
            self._timestamps.popleft()


def image_topic_specs(client: ClientConfig) -> list[ImageTopicSpec]:
    topic_root = f"/{client.namespace}"
    specs = [
        ImageTopicSpec("color", f"{topic_root}/color/image_raw"),
        ImageTopicSpec("depth_raw", f"{topic_root}/depth/image_rect_raw"),
    ]
    if client.depth.colorizer.enable:
        specs.append(ImageTopicSpec("depth_colorized", f"{topic_root}/depth/image_colorized"))
    return specs


def format_snapshot(snapshot: ImageStreamSnapshot) -> str:
    if not snapshot.has_frames:
        return f"{snapshot.label}=no frames yet"
    return (
        f"{snapshot.label}={snapshot.width}x{snapshot.height} "
        f"{snapshot.encoding} {snapshot.fps:.1f}Hz"
    )


def format_snapshots(snapshots: list[ImageStreamSnapshot]) -> str:
    return " ".join(format_snapshot(snapshot) for snapshot in snapshots)


def _qos_profile_from_name(name: str):
    from rclpy.qos import qos_profile_sensor_data, qos_profile_system_default

    if name == "system_default":
        return qos_profile_system_default
    return qos_profile_sensor_data


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Monitor actual RealSense image resolution and FPS.")
    parser.add_argument(
        "--config-file",
        default="",
        help="Optional bridge config path. Empty uses REALSENSE_BRIDGE_CONFIG or the repo default yaml.",
    )
    parser.add_argument(
        "--window-s",
        type=float,
        default=5.0,
        help="Rolling FPS window in seconds.",
    )
    parser.add_argument(
        "--print-interval-s",
        type=float,
        default=5.0,
        help="How often to print stream stats.",
    )
    return parser.parse_known_args(argv)[0]


def _validate_timing_args(args: argparse.Namespace) -> None:
    if args.window_s <= 0:
        raise ValueError("--window-s must be > 0")
    if args.print_interval_s <= 0:
        raise ValueError("--print-interval-s must be > 0")


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    _validate_timing_args(args)
    bridge_config = load_bridge_config(args.config_file)

    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import Image

    class ImageStreamMonitor(Node):
        def __init__(self) -> None:
            super().__init__("monitor_image_streams")
            qos_profile = _qos_profile_from_name(bridge_config.client.qos_profile)
            self._stats = {
                spec.label: ImageStreamStats(spec.label, args.window_s)
                for spec in image_topic_specs(bridge_config.client)
            }
            for spec in image_topic_specs(bridge_config.client):
                self.create_subscription(
                    Image,
                    spec.topic,
                    self._make_callback(spec.label),
                    qos_profile,
                )
            self.create_timer(args.print_interval_s, self._on_timer)
            self.get_logger().info(
                "Monitoring actual RealSense image streams: %s"
                % ", ".join(spec.topic for spec in image_topic_specs(bridge_config.client))
            )

        def _make_callback(self, label: str):
            def callback(msg: Image) -> None:
                now_s = self.get_clock().now().nanoseconds / 1_000_000_000.0
                self._stats[label].record(now_s, msg.width, msg.height, msg.encoding)

            return callback

        def _on_timer(self) -> None:
            now_s = self.get_clock().now().nanoseconds / 1_000_000_000.0
            snapshots = [stats.snapshot(now_s) for stats in self._stats.values()]
            self.get_logger().info("[stream-monitor] " + format_snapshots(snapshots))

    rclpy.init()
    node = ImageStreamMonitor()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
