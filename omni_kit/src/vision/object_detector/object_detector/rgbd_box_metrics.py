from __future__ import annotations

import math
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from object_detector.box_detector import BoxDetection, DetectionResult, detect_single_box
from object_detector.image_assist import (
    CameraModel,
    camera_model_from_info,
    detect_single_box_with_image_assist,
    image_msg_to_bgr,
)
from object_detector.rgbd_box_detector import _pointcloud2_to_xyz_array, default_vision_config_file
from object_detector.temporal_filter import TemporalBoxFilter, TemporalFilterStatus
from object_detector.transforms import Transform
from object_detector.vision_config import VisionPickingConfig, load_vision_picking_config


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _axis_angle_delta_rad(target_rad: float, reference_rad: float) -> float:
    return 0.5 * _normalize_angle(2.0 * (target_rad - reference_rad))


@dataclass(frozen=True)
class SeriesStats:
    count: int
    mean: float
    std: float
    min_value: float
    max_value: float

    @property
    def range(self) -> float:
        return self.max_value - self.min_value


@dataclass(frozen=True)
class CenterStats:
    x: SeriesStats
    y: SeriesStats
    z: SeriesStats


def _series_stats(values: list[float], *, scale: float = 1.0) -> SeriesStats | None:
    if not values:
        return None
    array = np.asarray(values, dtype=np.float64) * scale
    return SeriesStats(
        count=int(len(array)),
        mean=float(np.mean(array)),
        std=float(np.std(array)),
        min_value=float(np.min(array)),
        max_value=float(np.max(array)),
    )


def _center_stats(detections: list[BoxDetection]) -> CenterStats | None:
    if not detections:
        return None
    centers = np.asarray([detection.center_m for detection in detections], dtype=np.float64)
    return CenterStats(
        x=_series_stats(centers[:, 0].tolist(), scale=1000.0),
        y=_series_stats(centers[:, 1].tolist(), scale=1000.0),
        z=_series_stats(centers[:, 2].tolist(), scale=1000.0),
    )


def _axis_yaw_stats(angles_rad: list[float]) -> SeriesStats | None:
    if not angles_rad:
        return None
    sin_sum = sum(math.sin(angle * 2.0) for angle in angles_rad)
    cos_sum = sum(math.cos(angle * 2.0) for angle in angles_rad)
    mean_axis = 0.5 * math.atan2(sin_sum, cos_sum)
    deltas_deg = [
        math.degrees(_axis_angle_delta_rad(angle, mean_axis))
        for angle in angles_rad
    ]
    return _series_stats(deltas_deg)


def _format_counter(counter: Counter[str]) -> str:
    if not counter:
        return "none"
    return ", ".join(f"{key}={value}" for key, value in sorted(counter.items()))


def _format_series(stats: SeriesStats | None, unit: str) -> str:
    if stats is None:
        return "n/a"
    return (
        f"mean={stats.mean:.2f}{unit} std={stats.std:.2f}{unit} "
        f"range={stats.range:.2f}{unit} min={stats.min_value:.2f}{unit} max={stats.max_value:.2f}{unit}"
    )


def _format_center_stats(stats: CenterStats | None) -> str:
    if stats is None:
        return "n/a"
    return (
        f"x_std={stats.x.std:.2f}mm x_range={stats.x.range:.2f}mm "
        f"y_std={stats.y.std:.2f}mm y_range={stats.y.range:.2f}mm "
        f"z_std={stats.z.std:.2f}mm z_range={stats.z.range:.2f}mm"
    )


class DetectionMetricsCollector:
    def __init__(self) -> None:
        self.total_frames = 0
        self.error_count = 0
        self.raw_detections: list[BoxDetection] = []
        self.stable_detections: list[BoxDetection] = []
        self.rejection_reasons: Counter[str] = Counter()
        self.temporal_states: Counter[str] = Counter()
        self.image_assist_states: Counter[str] = Counter()
        self.roi_point_counts: list[float] = []
        self.downsampled_point_counts: list[float] = []
        self.cluster_counts: list[float] = []
        self.candidate_counts: list[float] = []
        self.yaw_confidences: list[float] = []

    def add_result(self, result: DetectionResult, temporal_status: TemporalFilterStatus) -> None:
        self.total_frames += 1
        self.roi_point_counts.append(float(result.roi_point_count))
        self.downsampled_point_counts.append(float(result.downsampled_point_count))
        self.cluster_counts.append(float(result.cluster_count))
        self.candidate_counts.append(float(result.candidate_count))
        self.temporal_states[temporal_status.state] += 1
        self.image_assist_states[result.image_assist_state] += 1

        if result.detection is None:
            self.rejection_reasons[result.reason] += 1
        else:
            self.raw_detections.append(result.detection)
            if result.detection.yaw_confidence is not None:
                self.yaw_confidences.append(result.detection.yaw_confidence)

        if temporal_status.detection is not None:
            self.stable_detections.append(temporal_status.detection)

    def add_error(self) -> None:
        self.error_count += 1

    def format_summary_lines(self, elapsed_sec: float) -> list[str]:
        frame_rate = self.total_frames / elapsed_sec if elapsed_sec > 0.0 else 0.0
        raw_rate = self.raw_detection_rate * 100.0
        stable_rate = self.stable_detection_rate * 100.0
        raw_yaw = _axis_yaw_stats([detection.long_axis_yaw_rad for detection in self.raw_detections])
        stable_yaw = _axis_yaw_stats([detection.long_axis_yaw_rad for detection in self.stable_detections])
        lines = [
            (
                "RGB-D box metrics: "
                f"frames={self.total_frames} elapsed={elapsed_sec:.2f}s rate={frame_rate:.2f}Hz "
                f"errors={self.error_count}"
            ),
            f"raw_detection_rate={raw_rate:.1f}% ({len(self.raw_detections)}/{self.total_frames})",
            f"stable_detection_rate={stable_rate:.1f}% ({len(self.stable_detections)}/{self.total_frames})",
            f"rejection_reasons={_format_counter(self.rejection_reasons)}",
            f"temporal_states={_format_counter(self.temporal_states)}",
            f"image_assist_states={_format_counter(self.image_assist_states)}",
            f"roi_points={_format_series(_series_stats(self.roi_point_counts), '')}",
            f"downsampled_points={_format_series(_series_stats(self.downsampled_point_counts), '')}",
            f"clusters={_format_series(_series_stats(self.cluster_counts), '')}",
            f"candidates={_format_series(_series_stats(self.candidate_counts), '')}",
            f"yaw_confidence={_format_series(_series_stats(self.yaw_confidences), '')}",
            f"raw_center={_format_center_stats(_center_stats(self.raw_detections))}",
            f"stable_center={_format_center_stats(_center_stats(self.stable_detections))}",
            f"raw_box_yaw={_format_series(raw_yaw, 'deg')}",
            f"stable_box_yaw={_format_series(stable_yaw, 'deg')}",
        ]
        return lines

    @property
    def raw_detection_rate(self) -> float:
        if self.total_frames == 0:
            return 0.0
        return len(self.raw_detections) / self.total_frames

    @property
    def stable_detection_rate(self) -> float:
        if self.total_frames == 0:
            return 0.0
        return len(self.stable_detections) / self.total_frames


class RgbdBoxMetricsNode:
    def __init__(self):
        import rclpy  # type: ignore
        from rclpy.qos import qos_profile_sensor_data  # type: ignore
        from sensor_msgs.msg import CameraInfo, Image, PointCloud2  # type: ignore
        from tf2_ros import Buffer, TransformListener  # type: ignore

        self._rclpy = rclpy
        self._node = rclpy.create_node("rgbd_box_metrics")
        self._node.declare_parameter("config_file", default_vision_config_file())
        self._node.declare_parameter("duration_sec", 10.0)
        self._config_file = self._node.get_parameter("config_file").get_parameter_value().string_value
        self._duration_sec = self._node.get_parameter("duration_sec").get_parameter_value().double_value
        if self._duration_sec <= 0.0:
            raise ValueError("duration_sec must be positive.")

        self._config: VisionPickingConfig = load_vision_picking_config(self._config_file)
        self._temporal_filter = (
            TemporalBoxFilter(self._config.detector.temporal_filter)
            if self._config.detector.temporal_filter is not None
            else None
        )
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self._node)
        self._metrics = DetectionMetricsCollector()
        self._started_at = time.monotonic()
        self._last_warning_at = 0.0
        self._latest_image: np.ndarray | None = None
        self._latest_image_at = 0.0
        self._latest_camera_model: CameraModel | None = None
        self._subscription = self._node.create_subscription(
            PointCloud2,
            self._config.pointcloud_topic,
            self._on_cloud,
            qos_profile_sensor_data,
        )
        self._image_sub = None
        self._camera_info_sub = None
        if self._config.image_assist is not None and self._config.image_assist.enabled:
            self._image_sub = self._node.create_subscription(
                Image,
                self._config.image_assist.image_topic,
                self._on_image,
                qos_profile_sensor_data,
            )
            self._camera_info_sub = self._node.create_subscription(
                CameraInfo,
                self._config.image_assist.camera_info_topic,
                self._on_camera_info,
                qos_profile_sensor_data,
            )
        self._node.get_logger().info(
            "RGB-D box metrics collecting: "
            f"input={self._config.pointcloud_topic} base_frame={self._config.base_frame} "
            f"duration={self._duration_sec:.1f}s config={Path(self._config_file)}"
        )

    def spin(self) -> None:
        while self._rclpy.ok() and time.monotonic() - self._started_at < self._duration_sec:
            self._rclpy.spin_once(self._node, timeout_sec=0.1)
        self._log_summary()

    def destroy(self) -> None:
        self._node.destroy_node()

    def _warn_throttled(self, message: str, interval_sec: float = 2.0) -> None:
        now = time.monotonic()
        if now - self._last_warning_at >= interval_sec:
            self._node.get_logger().warn(message)
            self._last_warning_at = now

    def _on_image(self, image_msg) -> None:
        try:
            self._latest_image = image_msg_to_bgr(image_msg)
            self._latest_image_at = time.monotonic()
        except Exception as exc:
            self._warn_throttled(f"RGB-D box metrics image conversion failed: {exc}")

    def _on_camera_info(self, camera_info) -> None:
        try:
            self._latest_camera_model = camera_model_from_info(camera_info, self._config.camera_frame)
        except Exception as exc:
            self._warn_throttled(f"RGB-D box metrics camera info parse failed: {exc}")

    def _cloud_in_base_frame(self, cloud):
        from rclpy.duration import Duration  # type: ignore
        from rclpy.time import Time  # type: ignore
        from tf2_sensor_msgs.tf2_sensor_msgs import do_transform_cloud  # type: ignore
        from tf2_ros import TransformException  # type: ignore

        source_frame = str(cloud.header.frame_id).strip()
        if not source_frame:
            raise RuntimeError("PointCloud2 header.frame_id is empty.")
        if source_frame == self._config.base_frame:
            return cloud

        try:
            transform = self._tf_buffer.lookup_transform(
                self._config.base_frame,
                source_frame,
                Time(),
                timeout=Duration(seconds=self._config.detector.tf_timeout_sec),
            )
        except TransformException as exc:
            raise RuntimeError(f"TF lookup failed {self._config.base_frame} <- {source_frame}: {exc}") from exc
        return do_transform_cloud(cloud, transform)

    def _base_to_camera_transform(self, camera_frame: str) -> Transform:
        from rclpy.duration import Duration  # type: ignore
        from rclpy.time import Time  # type: ignore
        from tf2_ros import TransformException  # type: ignore

        try:
            transform = self._tf_buffer.lookup_transform(
                camera_frame,
                self._config.base_frame,
                Time(),
                timeout=Duration(seconds=self._config.detector.tf_timeout_sec),
            )
        except TransformException as exc:
            raise RuntimeError(f"TF lookup failed {camera_frame} <- {self._config.base_frame}: {exc}") from exc
        transform_msg = transform.transform
        translation = transform_msg.translation
        rotation = transform_msg.rotation
        return Transform.from_quaternion_translation(
            (rotation.x, rotation.y, rotation.z, rotation.w),
            (translation.x, translation.y, translation.z),
        )

    def _image_assist_inputs(self) -> tuple[np.ndarray | None, CameraModel | None, Transform | None]:
        image_config = self._config.image_assist
        if image_config is None or not image_config.enabled:
            return None, None, None
        if self._latest_image is None or self._latest_camera_model is None:
            return None, None, None
        if time.monotonic() - self._latest_image_at > image_config.max_image_age_sec:
            return None, None, None
        try:
            base_to_camera = self._base_to_camera_transform(self._latest_camera_model.frame_id)
        except Exception as exc:
            self._warn_throttled(f"RGB-D box metrics image assist TF unavailable: {exc}")
            return None, None, None
        return self._latest_image, self._latest_camera_model, base_to_camera

    def _on_cloud(self, cloud) -> None:
        try:
            cloud_base = self._cloud_in_base_frame(cloud)
            points = _pointcloud2_to_xyz_array(cloud_base)
            image_bgr, camera_model, base_to_camera = self._image_assist_inputs()
            if self._config.image_assist is not None and self._config.image_assist.enabled:
                result = detect_single_box_with_image_assist(
                    points,
                    self._config.detector,
                    self._config.image_assist,
                    image_bgr=image_bgr,
                    camera_model=camera_model,
                    base_to_camera=base_to_camera,
                )
            else:
                result = detect_single_box(points, self._config.detector)
            temporal_status = self._temporal_status(result.detection)
            self._metrics.add_result(result, temporal_status)
        except Exception as exc:
            self._metrics.add_error()
            self._warn_throttled(f"RGB-D box metrics callback failed: {exc}")

    def _temporal_status(self, detection: BoxDetection | None) -> TemporalFilterStatus:
        if self._temporal_filter is None:
            return TemporalFilterStatus(
                detection=detection,
                state="raw",
                sample_count=1 if detection is not None else 0,
                reason="temporal filter disabled",
            )
        return self._temporal_filter.update(detection, time.monotonic())

    def _log_summary(self) -> None:
        elapsed_sec = max(time.monotonic() - self._started_at, 1e-9)
        for line in self._metrics.format_summary_lines(elapsed_sec):
            self._node.get_logger().info(line)


def main(args: list[str] | None = None) -> int:
    import rclpy  # type: ignore
    from rclpy.executors import ExternalShutdownException  # type: ignore

    rclpy.init(args=args)
    node = None
    try:
        node = RgbdBoxMetricsNode()
        node.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        return 0
    except Exception as exc:
        print(f"rgbd_box_metrics failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if node is not None:
            node.destroy()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
