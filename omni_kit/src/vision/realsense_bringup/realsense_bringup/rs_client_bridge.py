from __future__ import annotations

import argparse
import array
from dataclasses import dataclass
import threading
import time
from typing import Any

import numpy as np
import rclpy
from geometry_msgs.msg import TransformStamped
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data, qos_profile_system_default
from sensor_msgs.msg import CameraInfo, Image, PointCloud2, PointField
from std_msgs.msg import Header
from tf2_ros.static_transform_broadcaster import StaticTransformBroadcaster

from .config import BridgeConfig, load_bridge_config
from .network_device import (
    DdsDeviceSession,
    FrameBundle,
    FrameExtrinsics,
    FrameIntrinsics,
    FrameReadError,
    NetworkConnectionError,
    load_realsense_module,
    pack_rgb_u32,
)
from .tf_conversions import quaternion_xyzw_from_column_major_rotation


@dataclass(frozen=True)
class PointCloudWorkItem:
    header: Header
    bundle: FrameBundle


class LatestPointCloudWorkQueue:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._latest: Any | None = None
        self._closed = False

    def put_latest(self, item: Any) -> bool:
        with self._condition:
            if self._closed:
                return False
            self._latest = item
            self._condition.notify()
            return True

    def get(self) -> Any | None:
        with self._condition:
            while self._latest is None and not self._closed:
                self._condition.wait()
            if self._latest is None:
                return None
            item = self._latest
            self._latest = None
            return item

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._latest = None
            self._condition.notify_all()


class RealSenseClientBridge(Node):
    def __init__(self, bridge_config: BridgeConfig) -> None:
        super().__init__("rs_client_bridge")
        self._bridge_config = bridge_config
        self._client = bridge_config.client
        self._rs_module = load_realsense_module()
        self._session: DdsDeviceSession | None = None
        self._next_connect_monotonic = 0.0
        self._next_pointcloud_monotonic = 0.0
        self._frame_timeout_ms = max(1000, int(self._client.connect_timeout_s * 1000))
        self._stream_period_s = max(1.0 / max(self._client.color.fps, self._client.depth.fps), 0.01)
        self._pointcloud_period_s = 1.0 / self._client.pointcloud.max_hz
        self._stats_started_monotonic = time.monotonic()
        self._stats_published_frames = 0
        self._stats_published_pointclouds = 0
        self._pointcloud_work_queue: LatestPointCloudWorkQueue | None = None
        self._pointcloud_worker_thread: threading.Thread | None = None

        qos_profile = _qos_profile_from_name(self._client.qos_profile)
        topic_root = f"/{self._client.namespace}"
        self._color_pub = self.create_publisher(Image, f"{topic_root}/color/image_raw", qos_profile)
        self._color_info_pub = self.create_publisher(
            CameraInfo,
            f"{topic_root}/color/camera_info",
            qos_profile,
        )
        self._depth_pub = self.create_publisher(
            Image,
            f"{topic_root}/depth/image_rect_raw",
            qos_profile,
        )
        self._depth_info_pub = self.create_publisher(
            CameraInfo,
            f"{topic_root}/depth/camera_info",
            qos_profile,
        )
        self._depth_colorized_pub = None
        if self._client.depth.colorizer.enable:
            self._depth_colorized_pub = self.create_publisher(
                Image,
                f"{topic_root}/depth/image_colorized",
                qos_profile,
            )
        self._points_pub = None
        if self._client.pointcloud.enable:
            self._points_pub = self.create_publisher(
                PointCloud2,
                f"{topic_root}/depth/color/points",
                qos_profile,
            )
            self._pointcloud_work_queue = LatestPointCloudWorkQueue()
            self._pointcloud_worker_thread = threading.Thread(
                target=self._pointcloud_worker_loop,
                name="rs_client_bridge_pointcloud",
                daemon=True,
            )
            self._pointcloud_worker_thread.start()
        self._static_tf_broadcaster = StaticTransformBroadcaster(self)
        self._static_tf_published = False
        self._warned_missing_extrinsics = False
        self._warned_invalid_extrinsics = False
        self._timer = self.create_timer(self._stream_period_s, self._on_timer)

        self.get_logger().info(
            "Configured RealSense DDS client for domain=%s (namespace=%s, color=%sx%s@%s, depth=%sx%s@%s, depth_colorizer=%s, pointcloud=%s@%.1fHz)."
            % (
                self._bridge_config.dds.domain_id,
                self._client.namespace,
                self._client.color.width,
                self._client.color.height,
                self._client.color.fps,
                self._client.depth.width,
                self._client.depth.height,
                self._client.depth.fps,
                self._client.depth.colorizer.enable,
                self._client.pointcloud.enable,
                self._client.pointcloud.max_hz,
            )
        )

    def destroy_node(self) -> bool:
        self._stop_pointcloud_worker()
        self._close_session()
        return super().destroy_node()

    def _on_timer(self) -> None:
        if self._session is None:
            if time.monotonic() < self._next_connect_monotonic:
                return
            self._connect_session()
            return

        try:
            bundle = self._session.wait_for_frames(self._frame_timeout_ms)
            self._publish_bundle(bundle)
        except FrameReadError as exc:
            self.get_logger().warn(f"RealSense frame read failed: {exc}")
            self._close_session()
            self._next_connect_monotonic = time.monotonic() + self._client.retry_interval_s

    def _connect_session(self) -> None:
        try:
            self._session = DdsDeviceSession.connect(
                bridge_config=self._bridge_config,
                rs_module=self._rs_module,
            )
        except NetworkConnectionError as exc:
            self.get_logger().warn(
                f"RealSense DDS domain {self._bridge_config.dds.domain_id} connection failed: {exc}. "
                f"Retrying in {self._client.retry_interval_s:.1f}s."
            )
            self._next_connect_monotonic = time.monotonic() + self._client.retry_interval_s
            return

        self._next_connect_monotonic = 0.0
        self.get_logger().info(
            f"Connected to RealSense DDS domain {self._bridge_config.dds.domain_id}."
        )

    def _close_session(self) -> None:
        if self._session is not None:
            self._session.close()
            self._session = None

    def _publish_bundle(self, bundle: FrameBundle) -> None:
        stamp = self.get_clock().now().to_msg()
        color_header = Header(stamp=stamp, frame_id=self._client.frame_ids.color)
        depth_header = Header(stamp=stamp, frame_id=self._client.frame_ids.depth)
        point_header = Header(stamp=stamp, frame_id=self._client.frame_ids.pointcloud)
        self._maybe_publish_static_tf(bundle, stamp)

        if _has_subscribers(self._color_pub):
            self._color_pub.publish(
                _image_message(color_header, bundle.color_image, encoding="rgb8")
            )
        if _has_subscribers(self._color_info_pub):
            self._color_info_pub.publish(
                _camera_info_message(color_header, bundle.color_intrinsics)
            )
        if _has_subscribers(self._depth_pub):
            self._depth_pub.publish(
                _image_message(depth_header, bundle.depth_image, encoding="16UC1")
            )
        if (
            self._depth_colorized_pub is not None
            and bundle.colorized_depth_image is not None
            and _has_subscribers(self._depth_colorized_pub)
        ):
            self._depth_colorized_pub.publish(
                _image_message(depth_header, bundle.colorized_depth_image, encoding="rgb8")
            )
        if _has_subscribers(self._depth_info_pub):
            self._depth_info_pub.publish(
                _camera_info_message(depth_header, bundle.depth_intrinsics)
            )
        now = time.monotonic()
        if (
            self._points_pub is not None
            and now >= self._next_pointcloud_monotonic
            and _has_subscribers(self._points_pub)
        ):
            self._enqueue_pointcloud(point_header, bundle)
            self._next_pointcloud_monotonic = now + self._pointcloud_period_s
        self._record_publish_stats(now)

    def _enqueue_pointcloud(self, header: Header, bundle: FrameBundle) -> None:
        if self._pointcloud_work_queue is None:
            return
        self._pointcloud_work_queue.put_latest(PointCloudWorkItem(header=header, bundle=bundle))

    def _pointcloud_worker_loop(self) -> None:
        if self._pointcloud_work_queue is None or self._points_pub is None:
            return
        while True:
            item = self._pointcloud_work_queue.get()
            if item is None:
                return
            try:
                self._points_pub.publish(_pointcloud_message(item.header, item.bundle))
                self._stats_published_pointclouds += 1
            except Exception as exc:
                self.get_logger().warn(f"RealSense pointcloud publish failed: {exc}")

    def _stop_pointcloud_worker(self) -> None:
        if self._pointcloud_work_queue is not None:
            self._pointcloud_work_queue.close()
        if self._pointcloud_worker_thread is not None:
            self._pointcloud_worker_thread.join(timeout=2.0)
            if self._pointcloud_worker_thread.is_alive():
                self.get_logger().warn("RealSense pointcloud worker did not stop within 2s.")
        self._pointcloud_work_queue = None
        self._pointcloud_worker_thread = None

    def _record_publish_stats(self, now: float) -> None:
        self._stats_published_frames += 1
        elapsed = now - self._stats_started_monotonic
        if elapsed < 5.0:
            return

        fps = self._stats_published_frames / elapsed
        self.get_logger().info(
            "RealSense bridge loop: %.1fHz pointcloud=%.1fHz (subscribers: color=%s depth=%s depth_colorized=%s points=%s)"
            % (
                fps,
                self._stats_published_pointclouds / elapsed,
                self._color_pub.get_subscription_count(),
                self._depth_pub.get_subscription_count(),
                self._depth_colorized_pub.get_subscription_count()
                if self._depth_colorized_pub is not None
                else 0,
                self._points_pub.get_subscription_count() if self._points_pub is not None else 0,
            )
        )
        self._stats_started_monotonic = now
        self._stats_published_frames = 0
        self._stats_published_pointclouds = 0

    def _maybe_publish_static_tf(self, bundle: FrameBundle, stamp) -> None:
        if self._static_tf_published:
            return

        if bundle.depth_to_color_extrinsics is None:
            if not self._warned_missing_extrinsics:
                self.get_logger().warn(
                    "RealSense depth-to-color extrinsics are unavailable; "
                    "static TF will not be published until they can be read."
                )
                self._warned_missing_extrinsics = True
            return

        transforms: list[TransformStamped] = []
        if self._client.frame_ids.depth != self._client.frame_ids.color:
            try:
                transforms.append(
                    _depth_to_color_transform(
                        parent_frame_id=self._client.frame_ids.color,
                        child_frame_id=self._client.frame_ids.depth,
                        stamp=stamp,
                        extrinsics=bundle.depth_to_color_extrinsics,
                    )
                )
            except ValueError as exc:
                if not self._warned_invalid_extrinsics:
                    self.get_logger().warn(
                        f"RealSense depth-to-color extrinsics are invalid; "
                        f"static TF will not be published: {exc}"
                    )
                    self._warned_invalid_extrinsics = True
                return

        if (
            self._client.frame_ids.pointcloud != self._client.frame_ids.color
            and self._client.frame_ids.pointcloud != self._client.frame_ids.depth
        ):
            transforms.append(
                _identity_transform(
                    parent_frame_id=self._client.frame_ids.color,
                    child_frame_id=self._client.frame_ids.pointcloud,
                    stamp=stamp,
                )
            )

        if not transforms:
            return

        self._static_tf_broadcaster.sendTransform(transforms)
        self._static_tf_published = True
        self.get_logger().info(
            "Published RealSense static TF using D415 depth-to-color extrinsics."
        )


def _qos_profile_from_name(name: str):
    if name == "system_default":
        return qos_profile_system_default
    return qos_profile_sensor_data


def _has_subscribers(publisher) -> bool:
    return publisher.get_subscription_count() > 0


def _depth_to_color_transform(
    *,
    parent_frame_id: str,
    child_frame_id: str,
    stamp,
    extrinsics: FrameExtrinsics,
) -> TransformStamped:
    if len(extrinsics.translation) != 3:
        raise ValueError("RealSense extrinsics translation must contain 3 values.")
    transform = TransformStamped()
    transform.header.stamp = stamp
    transform.header.frame_id = parent_frame_id
    transform.child_frame_id = child_frame_id
    # librealsense depth_to_color maps depth points into color coordinates,
    # which matches a TF transform with color as parent and depth as child.
    transform.transform.translation.x = extrinsics.translation[0]
    transform.transform.translation.y = extrinsics.translation[1]
    transform.transform.translation.z = extrinsics.translation[2]
    qx, qy, qz, qw = quaternion_xyzw_from_column_major_rotation(extrinsics.rotation)
    transform.transform.rotation.x = qx
    transform.transform.rotation.y = qy
    transform.transform.rotation.z = qz
    transform.transform.rotation.w = qw
    return transform


def _identity_transform(*, parent_frame_id: str, child_frame_id: str, stamp) -> TransformStamped:
    transform = TransformStamped()
    transform.header.stamp = stamp
    transform.header.frame_id = parent_frame_id
    transform.child_frame_id = child_frame_id
    transform.transform.rotation.w = 1.0
    return transform


def _image_message(header: Header, image: np.ndarray, encoding: str) -> Image:
    msg = Image()
    msg.header = header
    msg.height = int(image.shape[0])
    msg.width = int(image.shape[1])
    msg.encoding = encoding
    msg.is_bigendian = False
    msg.step = int(image.strides[0])
    msg.data = _uint8_array_from_ndarray(image)
    return msg


def _camera_info_message(header: Header, intrinsics: FrameIntrinsics) -> CameraInfo:
    msg = CameraInfo()
    msg.header = header
    msg.height = intrinsics.height
    msg.width = intrinsics.width
    msg.distortion_model = _distortion_model(intrinsics.model)
    msg.d = list(intrinsics.coeffs)
    msg.k = [
        intrinsics.fx,
        0.0,
        intrinsics.ppx,
        0.0,
        intrinsics.fy,
        intrinsics.ppy,
        0.0,
        0.0,
        1.0,
    ]
    msg.r = [
        1.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        1.0,
    ]
    msg.p = [
        intrinsics.fx,
        0.0,
        intrinsics.ppx,
        0.0,
        0.0,
        intrinsics.fy,
        intrinsics.ppy,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
    ]
    return msg


def _distortion_model(name: str) -> str:
    lowered = name.lower()
    if "ftheta" in lowered or "kannala" in lowered:
        return "equidistant"
    return "plumb_bob"


def _pointcloud_message(header: Header, bundle: FrameBundle) -> PointCloud2:
    cloud_array = _pointcloud_array(bundle)
    msg = PointCloud2()
    msg.header = header
    msg.height = 1
    msg.width = int(cloud_array.shape[0])
    msg.fields = [
        PointField(name="x", offset=0, datatype=PointField.FLOAT32, count=1),
        PointField(name="y", offset=4, datatype=PointField.FLOAT32, count=1),
        PointField(name="z", offset=8, datatype=PointField.FLOAT32, count=1),
        PointField(name="rgb", offset=12, datatype=PointField.UINT32, count=1),
    ]
    msg.is_bigendian = False
    msg.point_step = int(cloud_array.dtype.itemsize)
    msg.row_step = int(cloud_array.dtype.itemsize * cloud_array.shape[0])
    msg.is_dense = False
    msg.data = _uint8_array_from_ndarray(cloud_array)
    return msg


def _uint8_array_from_ndarray(source: np.ndarray) -> array.array:
    contiguous = source if source.flags.c_contiguous else np.ascontiguousarray(source)
    data = array.array("B")
    data.frombytes(memoryview(contiguous).cast("B"))
    return data


def _pointcloud_array(bundle: FrameBundle) -> np.ndarray:
    intrinsics = bundle.color_intrinsics
    depth_m = bundle.aligned_depth_image.astype(np.float32) * bundle.depth_scale_m
    valid_mask = np.isfinite(depth_m) & (depth_m > 0.0)

    cloud_dtype = np.dtype(
        [("x", np.float32), ("y", np.float32), ("z", np.float32), ("rgb", np.uint32)]
    )
    if not np.any(valid_mask):
        return np.empty((0,), dtype=cloud_dtype)

    rows, cols = np.indices(depth_m.shape, dtype=np.float32)
    x = (cols - intrinsics.ppx) / intrinsics.fx * depth_m
    y = (rows - intrinsics.ppy) / intrinsics.fy * depth_m
    rgb = bundle.color_image.reshape(-1, 3)
    valid_flat = valid_mask.reshape(-1)

    cloud = np.empty((int(valid_flat.sum()),), dtype=cloud_dtype)
    cloud["x"] = x.reshape(-1)[valid_flat]
    cloud["y"] = y.reshape(-1)[valid_flat]
    cloud["z"] = depth_m.reshape(-1)[valid_flat]
    cloud["rgb"] = pack_rgb_u32(rgb[valid_flat])
    return cloud


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bridge RealSense DDS device to ROS sensor_msgs.")
    parser.add_argument(
        "--config-file",
        default="",
        help="Optional bridge config path. Empty uses REALSENSE_BRIDGE_CONFIG or the repo default yaml.",
    )
    return parser.parse_known_args(argv)[0]


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    bridge_config = load_bridge_config(args.config_file)
    rclpy.init()
    node = RealSenseClientBridge(bridge_config)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
