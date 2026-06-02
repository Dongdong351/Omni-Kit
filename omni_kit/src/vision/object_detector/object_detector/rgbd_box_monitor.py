from __future__ import annotations

import math
import os
import sys
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from object_detector.box_detector import (
    BoxDetection,
    DetectionResult,
    detect_single_box,
    yaw_to_marker_quaternion_xyzw,
)
from object_detector.image_assist import detect_single_box_with_image_assist
from object_detector.rgbd_box_detector import (
    _pointcloud2_to_xyz_array,
    default_vision_config_file,
    pnp_correction_enabled_parameter_override,
)
from object_detector.temporal_filter import TemporalBoxFilter, TemporalFilterStatus
from object_detector.transforms import Transform
from object_detector.vision_config import (
    VisionPickingConfig,
    load_vision_picking_config,
    with_image_assist_pnp_correction_enabled,
)


@dataclass(frozen=True)
class CameraModel:
    frame_id: str
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float


@dataclass(frozen=True)
class MarkerBoxSnapshot:
    frame_id: str
    center_m: tuple[float, float, float]
    dimensions_m: tuple[float, float, float]
    rotation_xyzw: tuple[float, float, float, float]


@dataclass(frozen=True)
class ClickTarget:
    label: str
    bbox_px: tuple[int, int, int, int]


_BOX_CORNER_SIGNS = (
    (-1.0, -1.0, -1.0),
    (-1.0, -1.0, 1.0),
    (-1.0, 1.0, -1.0),
    (-1.0, 1.0, 1.0),
    (1.0, -1.0, -1.0),
    (1.0, -1.0, 1.0),
    (1.0, 1.0, -1.0),
    (1.0, 1.0, 1.0),
)
_BOX_EDGES = (
    (0, 1),
    (0, 2),
    (0, 4),
    (1, 3),
    (1, 5),
    (2, 3),
    (2, 6),
    (3, 7),
    (4, 5),
    (4, 6),
    (5, 7),
    (6, 7),
)
_DEFAULT_GRID_COLS = 8
_DEFAULT_GRID_ROWS = 6
_GRID_DASH_PX = 10
_GRID_GAP_PX = 8
_GRID_LABEL_MARGIN_X_PX = 6
_GRID_LABEL_MARGIN_Y_PX = 18
_DETECTOR_MARKER_NAMESPACES = ("rgbd_box_detector", "pcl_box_detector")
_FOOTPRINT_CORNER_SIGNS = (
    (-1.0, -1.0),
    (1.0, -1.0),
    (1.0, 1.0),
    (-1.0, 1.0),
)
_AXIS_LABELS = ("x", "y", "z")
_AXIS_COLORS_BGR = (
    (40, 40, 255),
    (60, 220, 80),
    (255, 140, 40),
)


def normalize_grid_divisions(value: int, default: int) -> int:
    return value if value > 1 else default


def grid_line_positions(length_px: int, divisions: int) -> tuple[int, ...]:
    if length_px <= 1 or divisions <= 1:
        return ()

    positions: list[int] = []
    for index in range(1, divisions):
        position = int(round(length_px * index / divisions))
        if 0 < position < length_px - 1 and position not in positions:
            positions.append(position)
    return tuple(positions)


def grid_cell_labels(
    width_px: int,
    height_px: int,
    cols: int,
    rows: int,
) -> tuple[tuple[str, tuple[int, int]], ...]:
    if width_px <= 1 or height_px <= 1 or cols <= 1 or rows <= 1:
        return ()

    labels: list[tuple[str, tuple[int, int]]] = []
    for row in range(rows):
        y = int(round(height_px * row / rows)) + _GRID_LABEL_MARGIN_Y_PX
        y = min(max(_GRID_LABEL_MARGIN_Y_PX, y), height_px - 4)
        for col in range(cols):
            x = int(round(width_px * col / cols)) + _GRID_LABEL_MARGIN_X_PX
            x = min(max(_GRID_LABEL_MARGIN_X_PX, x), width_px - 4)
            labels.append((f"{col},{row}", (x, y)))
    return tuple(labels)


def label_at_image_point(
    targets: tuple[ClickTarget, ...],
    x_px: int,
    y_px: int,
) -> str | None:
    matches = []
    for target in targets:
        x1, y1, x2, y2 = target.bbox_px
        if x1 <= x_px <= x2 and y1 <= y_px <= y2:
            cx = (x1 + x2) * 0.5
            cy = (y1 + y2) * 0.5
            distance_sq = (float(x_px) - cx) ** 2 + (float(y_px) - cy) ** 2
            matches.append((distance_sq, target.label))
    if not matches:
        return None
    return min(matches, key=lambda item: item[0])[1]


def dashed_line_segments(
    start: tuple[int, int],
    end: tuple[int, int],
    *,
    dash_px: int = _GRID_DASH_PX,
    gap_px: int = _GRID_GAP_PX,
) -> tuple[tuple[tuple[int, int], tuple[int, int]], ...]:
    if dash_px <= 0 or gap_px < 0:
        return ()
    if start[0] != end[0] and start[1] != end[1]:
        raise ValueError("debug grid dashed lines must be horizontal or vertical.")

    vertical = start[0] == end[0]
    axis_start = start[1] if vertical else start[0]
    axis_end = end[1] if vertical else end[0]
    direction = 1 if axis_end >= axis_start else -1
    distance = abs(axis_end - axis_start)
    if distance == 0:
        return ()

    segments = []
    offset = 0
    while offset <= distance:
        segment_start = axis_start + direction * offset
        segment_end_offset = min(offset + dash_px, distance)
        segment_end = axis_start + direction * segment_end_offset
        if vertical:
            segments.append(((start[0], segment_start), (start[0], segment_end)))
        else:
            segments.append(((segment_start, start[1]), (segment_end, start[1])))
        offset += dash_px + gap_px
    return tuple(segments)


def camera_model_from_info(camera_info: Any, fallback_frame: str) -> CameraModel:
    matrix = list(camera_info.k)
    if len(matrix) != 9:
        raise ValueError("CameraInfo.k must contain 9 values.")
    frame_id = str(getattr(camera_info.header, "frame_id", "") or fallback_frame).strip()
    if not frame_id:
        raise ValueError("CameraInfo frame_id is empty and no fallback camera frame is configured.")
    return CameraModel(
        frame_id=frame_id,
        width=int(camera_info.width),
        height=int(camera_info.height),
        fx=float(matrix[0]),
        fy=float(matrix[4]),
        cx=float(matrix[2]),
        cy=float(matrix[5]),
    )


def image_msg_to_bgr(image_msg: Any) -> np.ndarray:
    import cv2  # type: ignore

    encoding = str(image_msg.encoding).lower()
    if encoding in {"rgb8", "bgr8", "8uc3"}:
        channels = 3
    elif encoding in {"rgba8", "bgra8", "8uc4"}:
        channels = 4
    elif encoding in {"mono8", "8uc1"}:
        channels = 1
    else:
        raise ValueError(f"unsupported image encoding for rgbd monitor: {image_msg.encoding!r}")

    width = int(image_msg.width)
    height = int(image_msg.height)
    step = int(image_msg.step)
    row_width = width * channels
    if step < row_width:
        raise ValueError("image step is smaller than width * channels.")

    array = np.frombuffer(bytes(image_msg.data), dtype=np.uint8)
    expected_min = step * height
    if array.size < expected_min:
        raise ValueError("image data is shorter than height * step.")
    pixels = array[:expected_min].reshape((height, step))[:, :row_width]

    if channels == 1:
        return cv2.cvtColor(pixels.reshape((height, width)), cv2.COLOR_GRAY2BGR)

    image = pixels.reshape((height, width, channels))
    if encoding == "rgb8":
        return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    if encoding == "rgba8":
        return cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
    if encoding in {"bgra8", "8uc4"}:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    return image


def bgr_image_msg_payload(image_bgr: np.ndarray) -> tuple[int, int, int, bytes]:
    image = np.asarray(image_bgr)
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("output image must be an HxWx3 BGR array.")
    if image.dtype != np.uint8:
        raise ValueError("output image must use uint8 pixels.")

    contiguous = np.ascontiguousarray(image)
    height, width = contiguous.shape[:2]
    return int(height), int(width), int(width * 3), contiguous.tobytes()


def pick_pose_display_key(pick_pose_msg: Any, index: int) -> str:
    label = str(getattr(pick_pose_msg, "label", "")).strip()
    if label:
        return label
    rank = int(getattr(pick_pose_msg, "rank", 0))
    if rank > 0:
        return f"rank_{rank}"
    return f"candidate_{index + 1}"


def _pick_pose_display_score(pick_pose_msg: Any, index: int) -> tuple[float, int, int, int]:
    confidence = float(getattr(pick_pose_msg, "confidence", float("-inf")))
    if not math.isfinite(confidence):
        confidence = float("-inf")
    selected = 1 if bool(getattr(pick_pose_msg, "selected", False)) else 0
    point_count = int(getattr(pick_pose_msg, "point_count", 0))
    return (confidence, selected, point_count, -index)


def best_pick_pose_msgs_by_label(pick_pose_msgs: tuple[Any, ...]) -> tuple[Any, ...]:
    ordered_keys: list[str] = []
    best_by_key: dict[str, tuple[tuple[float, int, int, int], Any]] = {}
    for index, pick_pose_msg in enumerate(pick_pose_msgs):
        key = pick_pose_display_key(pick_pose_msg, index)
        if key not in best_by_key:
            ordered_keys.append(key)
        score = _pick_pose_display_score(pick_pose_msg, index)
        current = best_by_key.get(key)
        if current is None or score > current[0]:
            best_by_key[key] = (score, pick_pose_msg)
    return tuple(best_by_key[key][1] for key in ordered_keys)


def _axis_length_m(dimensions_m: tuple[float, float, float]) -> float:
    return max(max(float(dimensions_m[0]), float(dimensions_m[1])) * 0.65, 0.03)


def oriented_box_corners_base(detection: BoxDetection) -> np.ndarray:
    long_half = detection.dimensions_m[0] * 0.5
    short_half = detection.dimensions_m[1] * 0.5
    height_half = detection.dimensions_m[2] * 0.5
    cos_yaw = math.cos(detection.long_axis_yaw_rad)
    sin_yaw = math.sin(detection.long_axis_yaw_rad)
    long_axis = np.asarray((cos_yaw, sin_yaw, 0.0), dtype=np.float64)
    short_axis = np.asarray((-sin_yaw, cos_yaw, 0.0), dtype=np.float64)
    z_axis = np.asarray((0.0, 0.0, 1.0), dtype=np.float64)
    center = np.asarray(detection.center_m, dtype=np.float64)

    corners = []
    for long_sign, short_sign, z_sign in _BOX_CORNER_SIGNS:
        corners.append(
            center
            + long_axis * (long_sign * long_half)
            + short_axis * (short_sign * short_half)
            + z_axis * (z_sign * height_half)
        )
    return np.asarray(corners, dtype=np.float64)


def oriented_box_footprint_corners_base(detection: BoxDetection) -> np.ndarray:
    long_half = detection.dimensions_m[0] * 0.5
    short_half = detection.dimensions_m[1] * 0.5
    cos_yaw = math.cos(detection.long_axis_yaw_rad)
    sin_yaw = math.sin(detection.long_axis_yaw_rad)
    long_axis = np.asarray((cos_yaw, sin_yaw, 0.0), dtype=np.float64)
    short_axis = np.asarray((-sin_yaw, cos_yaw, 0.0), dtype=np.float64)
    center = np.asarray(detection.center_m, dtype=np.float64)

    corners = []
    for long_sign, short_sign in _FOOTPRINT_CORNER_SIGNS:
        corners.append(
            center
            + long_axis * (long_sign * long_half)
            + short_axis * (short_sign * short_half)
        )
    return np.asarray(corners, dtype=np.float64)


def box_axis_endpoints_base(detection: BoxDetection) -> np.ndarray:
    center = np.asarray(detection.center_m, dtype=np.float64)
    axis_length = _axis_length_m(detection.dimensions_m)
    cos_yaw = math.cos(detection.long_axis_yaw_rad)
    sin_yaw = math.sin(detection.long_axis_yaw_rad)
    return np.asarray(
        (
            center,
            center + np.asarray((cos_yaw, sin_yaw, 0.0), dtype=np.float64) * axis_length,
            center + np.asarray((-sin_yaw, cos_yaw, 0.0), dtype=np.float64) * axis_length,
            center + np.asarray((0.0, 0.0, 1.0), dtype=np.float64) * axis_length,
        ),
        dtype=np.float64,
    )


def project_camera_points(points_camera: np.ndarray, camera_model: CameraModel) -> tuple[np.ndarray, np.ndarray]:
    points = np.asarray(points_camera, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("points_camera must be an Nx3 array.")

    z = points[:, 2]
    valid = np.isfinite(points).all(axis=1) & (z > 1e-6)
    pixels = np.full((len(points), 2), np.nan, dtype=np.float64)
    pixels[valid, 0] = camera_model.fx * points[valid, 0] / z[valid] + camera_model.cx
    pixels[valid, 1] = camera_model.fy * points[valid, 1] / z[valid] + camera_model.cy
    return pixels, valid


def projected_bbox_px(
    pixels: np.ndarray,
    valid: np.ndarray,
    image_width: int,
    image_height: int,
) -> tuple[int, int, int, int] | None:
    visible_pixels = pixels[valid]
    if len(visible_pixels) == 0:
        return None
    min_u, min_v = np.floor(np.min(visible_pixels, axis=0)).astype(int)
    max_u, max_v = np.ceil(np.max(visible_pixels, axis=0)).astype(int)
    if max_u < 0 or max_v < 0 or min_u >= image_width or min_v >= image_height:
        return None
    return (
        max(0, min_u),
        max(0, min_v),
        min(image_width - 1, max_u),
        min(image_height - 1, max_v),
    )


def marker_box_snapshot_from_markers(
    marker_array: Any,
    *,
    namespace: str | tuple[str, ...] = _DETECTOR_MARKER_NAMESPACES,
) -> MarkerBoxSnapshot | None:
    markers = tuple(getattr(marker_array, "markers", ()))
    accepted_namespaces = {namespace} if isinstance(namespace, str) else set(namespace)

    for marker in markers:
        if int(getattr(marker, "action", 0)) != 0:  # visualization_msgs/Marker.ADD
            continue
        if str(getattr(marker, "ns", "")) not in accepted_namespaces:
            continue
        if int(getattr(marker, "type", -1)) != 1:  # visualization_msgs/Marker.CUBE
            continue

        header = getattr(marker, "header", None)
        frame_id = str(getattr(header, "frame_id", "")).strip()
        pose = getattr(marker, "pose", None)
        position = getattr(pose, "position", None)
        orientation = getattr(pose, "orientation", None)
        scale = getattr(marker, "scale", None)
        if not frame_id or position is None or orientation is None or scale is None:
            continue
        dimensions = (float(scale.x), float(scale.y), float(scale.z))
        if any(value <= 0.0 for value in dimensions):
            continue
        return MarkerBoxSnapshot(
            frame_id=frame_id,
            center_m=(float(position.x), float(position.y), float(position.z)),
            dimensions_m=dimensions,
            rotation_xyzw=(
                float(orientation.x),
                float(orientation.y),
                float(orientation.z),
                float(orientation.w),
            ),
        )
    return None


def marker_box_corners_frame(snapshot: MarkerBoxSnapshot) -> np.ndarray:
    half = np.asarray(snapshot.dimensions_m, dtype=np.float64) * 0.5
    transform = Transform.from_quaternion_translation(snapshot.rotation_xyzw, snapshot.center_m)
    corners = []
    for x_sign, y_sign, z_sign in _BOX_CORNER_SIGNS:
        corners.append(
            transform.transform_point(
                (
                    x_sign * half[0],
                    y_sign * half[1],
                    z_sign * half[2],
                )
            )
        )
    return np.asarray(corners, dtype=np.float64)


def marker_box_footprint_corners_frame(snapshot: MarkerBoxSnapshot) -> np.ndarray:
    half = np.asarray(snapshot.dimensions_m, dtype=np.float64) * 0.5
    transform = Transform.from_quaternion_translation(snapshot.rotation_xyzw, snapshot.center_m)
    corners = []
    for x_sign, y_sign in _FOOTPRINT_CORNER_SIGNS:
        corners.append(
            transform.transform_point(
                (
                    x_sign * half[0],
                    y_sign * half[1],
                    0.0,
                )
            )
        )
    return np.asarray(corners, dtype=np.float64)


def marker_box_axis_endpoints_frame(snapshot: MarkerBoxSnapshot) -> np.ndarray:
    axis_length = _axis_length_m(snapshot.dimensions_m)
    transform = Transform.from_quaternion_translation(snapshot.rotation_xyzw, snapshot.center_m)
    return np.asarray(
        (
            snapshot.center_m,
            transform.transform_point((axis_length, 0.0, 0.0)),
            transform.transform_point((0.0, axis_length, 0.0)),
            transform.transform_point((0.0, 0.0, axis_length)),
        ),
        dtype=np.float64,
    )


def marker_box_yaw_rad(snapshot: MarkerBoxSnapshot) -> float:
    transform = Transform.from_quaternion_translation(snapshot.rotation_xyzw, snapshot.center_m)
    return math.atan2(transform.rotation[1][0], transform.rotation[0][0])


def pick_pose_msg_to_detection(pick_pose_msg: Any) -> BoxDetection:
    pose_msg = pick_pose_msg.pick_pose.pose
    orientation = pose_msg.orientation
    yaw_rad = float(getattr(pick_pose_msg, "yaw_rad", 0.0))
    long_axis_yaw_rad = float(getattr(pick_pose_msg, "long_axis_yaw_rad", yaw_rad - math.pi / 2.0))
    return BoxDetection(
        center_m=(
            float(pick_pose_msg.center_m.x),
            float(pick_pose_msg.center_m.y),
            float(pick_pose_msg.center_m.z),
        ),
        pick_position_m=(
            float(pose_msg.position.x),
            float(pose_msg.position.y),
            float(pose_msg.position.z),
        ),
        dimensions_m=(
            float(pick_pose_msg.dimensions_m.x),
            float(pick_pose_msg.dimensions_m.y),
            float(pick_pose_msg.dimensions_m.z),
        ),
        yaw_rad=yaw_rad,
        long_axis_yaw_rad=long_axis_yaw_rad,
        confidence=float(pick_pose_msg.confidence),
        point_count=int(pick_pose_msg.point_count),
        pose_rotation_xyzw=(
            float(orientation.x),
            float(orientation.y),
            float(orientation.z),
            float(orientation.w),
        ),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(long_axis_yaw_rad),
        yaw_source=str(getattr(pick_pose_msg, "yaw_source", "")),
        yaw_confidence=(
            None
            if float(getattr(pick_pose_msg, "yaw_confidence", -1.0)) < 0.0
            else float(pick_pose_msg.yaw_confidence)
        ),
        support_snapped=bool(getattr(pick_pose_msg, "support_snapped", False)),
        support_height_m=float(getattr(pick_pose_msg, "support_height_m", 0.0)),
    )


def transform_stamped_to_transform(transform_stamped: Any) -> Transform:
    transform = transform_stamped.transform
    translation = transform.translation
    rotation = transform.rotation
    return Transform.from_quaternion_translation(
        (rotation.x, rotation.y, rotation.z, rotation.w),
        (translation.x, translation.y, translation.z),
    )


class RgbdBoxMonitorNode:
    def __init__(self):
        import cv2  # type: ignore
        import rclpy  # type: ignore
        from rclpy.qos import qos_profile_sensor_data  # type: ignore
        from geometry_msgs.msg import PoseStamped  # type: ignore
        from sensor_msgs.msg import CameraInfo, Image, PointCloud2  # type: ignore
        from tf2_ros import Buffer, TransformListener  # type: ignore
        from visualization_msgs.msg import MarkerArray  # type: ignore
        from voice_robot_interfaces.msg import VisionPickPoseArray  # type: ignore
        from voice_robot_interfaces.srv import SelectVisionPickPose  # type: ignore

        self._cv2 = cv2
        self._rclpy = rclpy
        self._node = rclpy.create_node("rgbd_box_monitor")
        self._node.declare_parameter("config_file", default_vision_config_file())
        pnp_correction_enabled = pnp_correction_enabled_parameter_override(self._node)
        self._node.declare_parameter("image_topic", "/camera/color/image_raw")
        self._node.declare_parameter("camera_info_topic", "/camera/color/camera_info")
        self._node.declare_parameter("window_name", "RGB-D Box Detector")
        self._node.declare_parameter("monitor_period_sec", 0.2)
        self._node.declare_parameter("pointcloud_analysis_enabled", False)
        self._node.declare_parameter("output_image_topic", "/vision/rgbd_box_detector/image")
        self._node.declare_parameter("display_enabled", bool(os.environ.get("DISPLAY")))
        self._node.declare_parameter("pick_pose_topic", "")
        self._node.declare_parameter("pick_poses_topic", "")
        self._node.declare_parameter("debug_markers_topic", "")
        self._node.declare_parameter("debug_grid_enabled", False)
        self._node.declare_parameter("debug_grid_cols", _DEFAULT_GRID_COLS)
        self._node.declare_parameter("debug_grid_rows", _DEFAULT_GRID_ROWS)
        self._node.declare_parameter("debug_grid_labels_enabled", True)

        self._config_file = self._node.get_parameter("config_file").get_parameter_value().string_value
        self._image_topic = self._node.get_parameter("image_topic").get_parameter_value().string_value
        self._camera_info_topic = self._node.get_parameter("camera_info_topic").get_parameter_value().string_value
        self._window_name = self._node.get_parameter("window_name").get_parameter_value().string_value
        self._monitor_period_sec = (
            self._node.get_parameter("monitor_period_sec").get_parameter_value().double_value
        )
        if self._monitor_period_sec <= 0.0:
            self._monitor_period_sec = 0.2
        self._pointcloud_analysis_enabled = (
            self._node.get_parameter("pointcloud_analysis_enabled").get_parameter_value().bool_value
        )
        self._output_image_topic = (
            self._node.get_parameter("output_image_topic").get_parameter_value().string_value.strip()
        )
        self._display_enabled = (
            self._node.get_parameter("display_enabled").get_parameter_value().bool_value
        )
        self._debug_grid_enabled = (
            self._node.get_parameter("debug_grid_enabled").get_parameter_value().bool_value
        )
        self._debug_grid_cols = normalize_grid_divisions(
            self._node.get_parameter("debug_grid_cols").get_parameter_value().integer_value,
            _DEFAULT_GRID_COLS,
        )
        self._debug_grid_rows = normalize_grid_divisions(
            self._node.get_parameter("debug_grid_rows").get_parameter_value().integer_value,
            _DEFAULT_GRID_ROWS,
        )
        self._debug_grid_labels_enabled = (
            self._node.get_parameter("debug_grid_labels_enabled").get_parameter_value().bool_value
        )

        self._config: VisionPickingConfig = with_image_assist_pnp_correction_enabled(
            load_vision_picking_config(self._config_file),
            pnp_correction_enabled,
        )
        configured_pick_pose_topic = (
            self._node.get_parameter("pick_pose_topic").get_parameter_value().string_value.strip()
        )
        configured_pick_poses_topic = (
            self._node.get_parameter("pick_poses_topic").get_parameter_value().string_value.strip()
        )
        configured_debug_markers_topic = (
            self._node.get_parameter("debug_markers_topic").get_parameter_value().string_value.strip()
        )
        self._pick_pose_topic = configured_pick_pose_topic or self._config.detector.pick_pose_topic
        self._pick_poses_topic = configured_pick_poses_topic or self._config.detector.pick_poses_topic
        self._debug_markers_topic = (
            configured_debug_markers_topic or self._config.detector.debug_markers_topic
        )
        self._temporal_filter = (
            TemporalBoxFilter(self._config.detector.temporal_filter)
            if self._pointcloud_analysis_enabled and self._config.detector.temporal_filter is not None
            else None
        )
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self._node)
        self._latest_image: np.ndarray | None = None
        self._latest_image_header: Any | None = None
        self._latest_camera_model: CameraModel | None = None
        self._latest_pick_poses: Any | None = None
        self._latest_pick_pose: Any | None = None
        self._latest_marker_box: MarkerBoxSnapshot | None = None
        self._latest_click_targets: tuple[ClickTarget, ...] = ()
        self._last_detector_update_at = 0.0
        self._last_warning_at = 0.0
        self._last_processed_at = 0.0
        self._window_ready = False
        self._display_disabled = not self._display_enabled
        self._output_image_pub = (
            self._node.create_publisher(Image, self._output_image_topic, qos_profile_sensor_data)
            if self._output_image_topic
            else None
        )

        self._image_sub = self._node.create_subscription(
            Image,
            self._image_topic,
            self._on_image,
            qos_profile_sensor_data,
        )
        self._camera_info_sub = self._node.create_subscription(
            CameraInfo,
            self._camera_info_topic,
            self._on_camera_info,
            qos_profile_sensor_data,
        )
        self._pose_sub = self._node.create_subscription(
            PoseStamped,
            self._pick_pose_topic,
            self._on_pick_pose,
            10,
        )
        self._poses_sub = self._node.create_subscription(
            VisionPickPoseArray,
            self._pick_poses_topic,
            self._on_pick_poses,
            10,
        )
        self._markers_sub = self._node.create_subscription(
            MarkerArray,
            self._debug_markers_topic,
            self._on_markers,
            10,
        )
        self._select_client = self._node.create_client(
            SelectVisionPickPose,
            "/vision/select_pick_pose",
        )
        self._cloud_sub = None
        if self._pointcloud_analysis_enabled:
            self._cloud_sub = self._node.create_subscription(
                PointCloud2,
                self._config.pointcloud_topic,
                self._on_cloud,
                qos_profile_sensor_data,
            )
        self._node.get_logger().info(
            "RGB-D box monitor ready: "
            f"image={self._image_topic} camera_info={self._camera_info_topic} "
            f"pick_pose={self._pick_pose_topic} pick_poses={self._pick_poses_topic} "
            f"markers={self._debug_markers_topic} "
            f"pointcloud_analysis={self._pointcloud_analysis_enabled} "
            f"pointcloud={self._config.pointcloud_topic if self._pointcloud_analysis_enabled else 'disabled'} "
            f"output_image={self._output_image_topic if self._output_image_topic else 'disabled'} "
            f"display={self._display_enabled} "
            f"window={self._window_name!r} "
            f"debug_grid={self._debug_grid_enabled} "
            f"grid={self._debug_grid_cols}x{self._debug_grid_rows} "
            f"grid_labels={self._debug_grid_labels_enabled}"
        )

    def spin(self) -> None:
        self._rclpy.spin(self._node)

    def destroy(self) -> None:
        if self._window_ready:
            try:
                self._cv2.destroyWindow(self._window_name)
            except Exception:
                pass
        self._node.destroy_node()

    def _warn_throttled(self, message: str, interval_sec: float = 2.0) -> None:
        now = time.monotonic()
        if now - self._last_warning_at >= interval_sec:
            self._node.get_logger().warn(message)
            self._last_warning_at = now

    def _on_image(self, image_msg) -> None:
        try:
            self._latest_image = image_msg_to_bgr(image_msg)
            self._latest_image_header = getattr(image_msg, "header", None)
            if not self._pointcloud_analysis_enabled:
                self._render_detector_overlay_if_due()
        except Exception as exc:
            self._warn_throttled(f"RGB-D box monitor image conversion failed: {exc}")

    def _on_camera_info(self, camera_info) -> None:
        try:
            self._latest_camera_model = camera_model_from_info(camera_info, self._config.camera_frame)
            if not self._pointcloud_analysis_enabled:
                self._render_detector_overlay_if_due()
        except Exception as exc:
            self._warn_throttled(f"RGB-D box monitor camera info parse failed: {exc}")

    def _on_pick_pose(self, pose_msg) -> None:
        self._latest_pick_pose = pose_msg
        self._last_detector_update_at = time.monotonic()
        if not self._pointcloud_analysis_enabled:
            self._render_detector_overlay_if_due(force=True)

    def _on_pick_poses(self, pick_poses_msg) -> None:
        self._latest_pick_poses = pick_poses_msg
        self._last_detector_update_at = time.monotonic()
        if not self._pointcloud_analysis_enabled:
            self._render_detector_overlay_if_due(force=True)

    def _on_markers(self, marker_array) -> None:
        self._latest_marker_box = marker_box_snapshot_from_markers(marker_array)
        self._last_detector_update_at = time.monotonic()
        if not self._pointcloud_analysis_enabled:
            self._render_detector_overlay_if_due(force=True)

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
        return self._frame_to_camera_transform(camera_frame, self._config.base_frame)

    def _frame_to_camera_transform(self, camera_frame: str, source_frame: str) -> Transform:
        from rclpy.duration import Duration  # type: ignore
        from rclpy.time import Time  # type: ignore
        from tf2_ros import TransformException  # type: ignore

        try:
            transform = self._tf_buffer.lookup_transform(
                camera_frame,
                source_frame,
                Time(),
                timeout=Duration(seconds=self._config.detector.tf_timeout_sec),
            )
        except TransformException as exc:
            raise RuntimeError(f"TF lookup failed {camera_frame} <- {source_frame}: {exc}") from exc
        return transform_stamped_to_transform(transform)

    def _render_detector_overlay_if_due(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_processed_at < self._monitor_period_sec:
            return
        self._last_processed_at = now
        self._render_detector_overlay()

    def _render_detector_overlay(self) -> None:
        image = self._latest_image
        if image is None:
            return

        canvas = image.copy()
        self._draw_debug_grid(canvas)
        if self._latest_camera_model is None:
            self._draw_status_panel(canvas, ["RGB-D Box Monitor", "waiting for camera_info"], ok=False)
            self._show(canvas)
            return

        if self._latest_pick_poses is not None:
            detections = tuple(getattr(self._latest_pick_poses, "detections", ()))
            display_detections = best_pick_pose_msgs_by_label(detections)
            age_s = max(0.0, time.monotonic() - self._last_detector_update_at)
            selected_label = str(getattr(self._latest_pick_poses, "selected_label", ""))
            selection_state = str(getattr(self._latest_pick_poses, "selection_state", "unselected"))
            lines = [
                f"RGB-D Boxes: {len(display_detections)}/{len(detections)} shown age={age_s:.1f}s",
                f"selection={selection_state} {selected_label}".strip(),
            ]
            reason = str(getattr(self._latest_pick_poses, "reason", ""))
            if not detections and reason:
                lines.append(reason)
            try:
                drawn = self._draw_pick_pose_detections(canvas, display_detections, self._latest_camera_model)
                if drawn < len(display_detections):
                    lines.append(f"visible={drawn}/{len(display_detections)}")
            except Exception as exc:
                lines.append("pick pose projection failed")
                self._warn_throttled(f"RGB-D box monitor pick pose projection failed: {exc}")
            self._draw_status_panel(canvas, lines, ok=bool(detections))
            self._show(canvas)
            return

        marker_box = self._latest_marker_box
        if marker_box is None:
            lines = ["RGB-D Box: waiting for detector"]
            if self._latest_pick_pose is not None:
                lines.append("pick pose received; waiting for box marker")
            self._draw_status_panel(canvas, lines, ok=False)
            self._show(canvas)
            return

        dims_mm = tuple(value * 1000.0 for value in marker_box.dimensions_m)
        age_s = max(0.0, time.monotonic() - self._last_detector_update_at)
        lines = [
            "RGB-D Box: detector result",
            f"dims={dims_mm[0]:.0f}x{dims_mm[1]:.0f}x{dims_mm[2]:.0f}mm age={age_s:.1f}s",
        ]
        try:
            if not self._draw_marker_box(canvas, marker_box, self._latest_camera_model):
                lines.append("bbox projection outside image")
        except Exception as exc:
            lines.append("bbox projection failed")
            self._warn_throttled(f"RGB-D box monitor marker projection failed: {exc}")

        self._draw_status_panel(canvas, lines, ok=True)
        self._show(canvas)

    def _on_cloud(self, cloud) -> None:
        now = time.monotonic()
        if now - self._last_processed_at < self._monitor_period_sec:
            return
        self._last_processed_at = now

        if self._latest_image is None:
            self._warn_throttled("RGB-D box monitor waiting for color image.")
            return
        if self._latest_camera_model is None:
            self._show_status_only(["RGB-D Box Monitor", "waiting for camera_info"])
            return

        try:
            cloud_base = self._cloud_in_base_frame(cloud)
            points = _pointcloud2_to_xyz_array(cloud_base)
            base_to_camera = None
            if self._config.image_assist is not None and self._config.image_assist.enabled:
                try:
                    base_to_camera = self._base_to_camera_transform(self._latest_camera_model.frame_id)
                except Exception as exc:
                    self._warn_throttled(f"RGB-D box monitor image assist TF unavailable: {exc}")
            if self._config.image_assist is not None and self._config.image_assist.enabled:
                result = detect_single_box_with_image_assist(
                    points,
                    self._config.detector,
                    self._config.image_assist,
                    image_bgr=self._latest_image,
                    camera_model=self._latest_camera_model,
                    base_to_camera=base_to_camera,
                )
            else:
                result = detect_single_box(points, self._config.detector)
            self._render_result(result, self._temporal_status(result.detection))
        except Exception as exc:
            self._show_status_only(["RGB-D Box Monitor", f"callback failed: {exc}"])
            self._warn_throttled(f"RGB-D box monitor callback failed: {exc}")

    def _temporal_status(self, detection: BoxDetection | None) -> TemporalFilterStatus:
        if self._temporal_filter is None:
            return TemporalFilterStatus(
                detection=detection,
                state="raw",
                sample_count=1 if detection is not None else 0,
                reason="temporal filter disabled",
            )
        return self._temporal_filter.update(detection, time.monotonic())

    def _render_result(self, result: DetectionResult, temporal_status: TemporalFilterStatus) -> None:
        image = self._latest_image
        camera_model = self._latest_camera_model
        if image is None or camera_model is None:
            return

        canvas = image.copy()
        self._draw_debug_grid(canvas)
        lines = []
        if temporal_status.detection is None:
            lines = [
                f"RGB-D Box: {temporal_status.state}",
                temporal_status.reason if result.detection is not None else result.reason,
                (
                    f"finite={result.finite_point_count} roi={result.roi_point_count} "
                    f"downsampled={result.downsampled_point_count} clusters={result.cluster_count}"
                ),
            ]
        else:
            detection = temporal_status.detection
            dims_mm = tuple(value * 1000.0 for value in detection.dimensions_m)
            lines = [
                f"RGB-D Box: OK {temporal_status.state} conf={detection.confidence:.2f}",
                f"dims={dims_mm[0]:.0f}x{dims_mm[1]:.0f}x{dims_mm[2]:.0f}mm",
                f"samples={temporal_status.sample_count} points={detection.point_count}",
            ]
            if result.image_assist_state != "disabled":
                yaw_conf = "n/a" if detection.yaw_confidence is None else f"{detection.yaw_confidence:.2f}"
                lines.append(f"assist={result.image_assist_state} yaw_conf={yaw_conf}")
            try:
                if not self._draw_detection_box(canvas, detection, camera_model):
                    lines.append("bbox projection outside image")
            except Exception as exc:
                lines.append("bbox projection failed")
                self._warn_throttled(f"RGB-D box monitor projection failed: {exc}")

        self._draw_status_panel(canvas, lines, ok=temporal_status.detection is not None)
        self._show(canvas)

    def _draw_detection_box(self, canvas: np.ndarray, detection: BoxDetection, camera_model: CameraModel) -> bool:
        base_to_camera = self._base_to_camera_transform(camera_model.frame_id)
        bbox = self._draw_detection_box_with_transform(
            canvas,
            detection,
            camera_model,
            base_to_camera,
            color=(0, 255, 80),
            thickness=2,
        )
        if bbox is not None:
            self._draw_detection_label(canvas, "box", detection, bbox, selected=False)
        return bbox is not None

    def _project_frame_points(
        self,
        points_frame: np.ndarray,
        frame_to_camera: Transform,
        camera_model: CameraModel,
    ) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int, int] | None]:
        points_camera = np.asarray(
            [frame_to_camera.transform_point(point) for point in points_frame],
            dtype=np.float64,
        )
        pixels, valid = project_camera_points(points_camera, camera_model)
        bbox = projected_bbox_px(pixels, valid, camera_model.width, camera_model.height)
        return pixels, valid, bbox

    def _draw_projected_polyline(
        self,
        canvas: np.ndarray,
        pixels: np.ndarray,
        valid: np.ndarray,
        *,
        closed: bool,
        color: tuple[int, int, int],
        thickness: int,
    ) -> None:
        point_count = len(pixels)
        if point_count < 2:
            return
        edge_count = point_count if closed else point_count - 1
        for index in range(edge_count):
            next_index = (index + 1) % point_count
            if not valid[index] or not valid[next_index]:
                continue
            p1 = tuple(int(round(value)) for value in pixels[index])
            p2 = tuple(int(round(value)) for value in pixels[next_index])
            self._cv2.line(canvas, p1, p2, color, thickness, self._cv2.LINE_AA)

    def _draw_axis_triad(
        self,
        canvas: np.ndarray,
        axis_points_frame: np.ndarray,
        frame_to_camera: Transform,
        camera_model: CameraModel,
        *,
        thickness: int,
    ) -> None:
        pixels, valid, _bbox = self._project_frame_points(axis_points_frame, frame_to_camera, camera_model)
        if len(pixels) != 4 or not valid[0]:
            return
        center = tuple(int(round(value)) for value in pixels[0])
        self._cv2.circle(canvas, center, 4, (255, 255, 255), -1, self._cv2.LINE_AA)
        self._cv2.circle(canvas, center, 6, (20, 20, 20), 1, self._cv2.LINE_AA)
        for axis_index, (label, color) in enumerate(zip(_AXIS_LABELS, _AXIS_COLORS_BGR), start=1):
            if not valid[axis_index]:
                continue
            endpoint = tuple(int(round(value)) for value in pixels[axis_index])
            self._cv2.arrowedLine(
                canvas,
                center,
                endpoint,
                color,
                max(1, thickness),
                self._cv2.LINE_AA,
                tipLength=0.28,
            )
            self._draw_small_text(canvas, label, (endpoint[0] + 4, endpoint[1] - 4), color)

    def _draw_small_text(
        self,
        canvas: np.ndarray,
        text: str,
        origin: tuple[int, int],
        color: tuple[int, int, int],
    ) -> None:
        font = self._cv2.FONT_HERSHEY_SIMPLEX
        scale = 0.42
        thickness = 1
        x = min(max(3, origin[0]), max(3, canvas.shape[1] - 12))
        y = min(max(12, origin[1]), max(12, canvas.shape[0] - 4))
        self._cv2.putText(canvas, text, (x, y), font, scale, (0, 0, 0), 3, self._cv2.LINE_AA)
        self._cv2.putText(canvas, text, (x, y), font, scale, color, thickness, self._cv2.LINE_AA)

    def _draw_detection_box_with_transform(
        self,
        canvas: np.ndarray,
        detection: BoxDetection,
        camera_model: CameraModel,
        base_to_camera: Transform,
        *,
        color: tuple[int, int, int],
        thickness: int,
    ) -> tuple[int, int, int, int] | None:
        corners_base = oriented_box_footprint_corners_base(detection)
        pixels, valid, bbox = self._project_frame_points(corners_base, base_to_camera, camera_model)
        if bbox is None:
            return None

        self._draw_projected_polyline(canvas, pixels, valid, closed=True, color=color, thickness=thickness)
        self._draw_axis_triad(
            canvas,
            box_axis_endpoints_base(detection),
            base_to_camera,
            camera_model,
            thickness=thickness,
        )
        return bbox

    def _draw_pick_pose_detections(
        self,
        canvas: np.ndarray,
        pick_pose_msgs: tuple[Any, ...],
        camera_model: CameraModel,
    ) -> int:
        base_to_camera = self._base_to_camera_transform(camera_model.frame_id)
        click_targets: list[ClickTarget] = []
        drawn = 0
        for index, pick_pose_msg in enumerate(pick_pose_msgs):
            detection = pick_pose_msg_to_detection(pick_pose_msg)
            selected = bool(getattr(pick_pose_msg, "selected", False))
            color = (0, 230, 255) if selected else (0, 255, 80)
            thickness = 3 if selected else 2
            bbox = self._draw_detection_box_with_transform(
                canvas,
                detection,
                camera_model,
                base_to_camera,
                color=color,
                thickness=thickness,
            )
            if bbox is None:
                continue
            drawn += 1
            label = str(getattr(pick_pose_msg, "label", ""))
            display_label = label.strip() or pick_pose_display_key(pick_pose_msg, index)
            if display_label:
                self._draw_detection_label(canvas, display_label, detection, bbox, selected=selected)
            if label:
                click_targets.append(ClickTarget(label=label, bbox_px=bbox))
        self._latest_click_targets = tuple(click_targets)
        return drawn

    def _draw_detection_label(
        self,
        canvas: np.ndarray,
        label: str,
        detection: BoxDetection,
        bbox: tuple[int, int, int, int],
        *,
        selected: bool,
    ) -> None:
        lines = (
            f"{label} conf={detection.confidence:.2f}",
            (
                f"x={detection.center_m[0]:.3f} y={detection.center_m[1]:.3f} "
                f"yaw={math.degrees(detection.long_axis_yaw_rad):.1f}deg"
            ),
        )
        self._draw_pose_label(canvas, lines, bbox, selected=selected)

    def _draw_marker_label(
        self,
        canvas: np.ndarray,
        marker_box: MarkerBoxSnapshot,
        bbox: tuple[int, int, int, int],
    ) -> None:
        yaw_deg = math.degrees(marker_box_yaw_rad(marker_box))
        lines = (
            "detector result",
            f"x={marker_box.center_m[0]:.3f} y={marker_box.center_m[1]:.3f} yaw={yaw_deg:.1f}deg",
        )
        self._draw_pose_label(canvas, lines, bbox, selected=False)

    def _draw_pose_label(
        self,
        canvas: np.ndarray,
        lines: tuple[str, ...],
        bbox: tuple[int, int, int, int],
        *,
        selected: bool,
    ) -> None:
        x1, y1, _, _ = bbox
        font = self._cv2.FONT_HERSHEY_SIMPLEX
        scale = 0.48
        thickness = 1
        text_sizes = [self._cv2.getTextSize(line, font, scale, thickness)[0] for line in lines]
        text_width = max((size[0] for size in text_sizes), default=0)
        line_height = max((size[1] for size in text_sizes), default=12) + 6
        bg_width = text_width + 12
        bg_height = len(lines) * line_height + 8
        image_height, image_width = canvas.shape[:2]
        left = max(4, min(x1, max(4, image_width - bg_width - 4)))
        top = y1 - bg_height - 6
        if top < 4:
            top = min(max(4, bbox[3] + 6), max(4, image_height - bg_height - 4))
        bg_color = (35, 105, 105) if selected else (20, 20, 20)
        text_color = (255, 255, 255)
        self._cv2.rectangle(
            canvas,
            (left, top),
            (left + bg_width, top + bg_height),
            bg_color,
            -1,
        )
        for index, line in enumerate(lines):
            origin = (left + 6, top + 6 + (index + 1) * line_height - 5)
            self._cv2.putText(canvas, line, origin, font, scale, (0, 0, 0), 3, self._cv2.LINE_AA)
            self._cv2.putText(canvas, line, origin, font, scale, text_color, thickness, self._cv2.LINE_AA)

    def _draw_marker_box(
        self,
        canvas: np.ndarray,
        marker_box: MarkerBoxSnapshot,
        camera_model: CameraModel,
    ) -> bool:
        frame_to_camera = self._frame_to_camera_transform(camera_model.frame_id, marker_box.frame_id)
        pixels, valid, bbox = self._project_frame_points(
            marker_box_footprint_corners_frame(marker_box),
            frame_to_camera,
            camera_model,
        )
        if bbox is None:
            return False

        self._draw_projected_polyline(canvas, pixels, valid, closed=True, color=(0, 255, 80), thickness=2)
        self._draw_axis_triad(
            canvas,
            marker_box_axis_endpoints_frame(marker_box),
            frame_to_camera,
            camera_model,
            thickness=2,
        )
        self._draw_marker_label(canvas, marker_box, bbox)
        return True

    def _show_status_only(self, lines: list[str]) -> None:
        if self._latest_image is None:
            return
        canvas = self._latest_image.copy()
        self._draw_debug_grid(canvas)
        self._draw_status_panel(canvas, lines, ok=False)
        self._show(canvas)

    def _draw_debug_grid(self, image: np.ndarray) -> None:
        if not self._debug_grid_enabled:
            return
        height, width = image.shape[:2]
        overlay = image.copy()
        color = (190, 190, 190)
        for x in grid_line_positions(width, self._debug_grid_cols):
            for p1, p2 in dashed_line_segments((x, 0), (x, height - 1)):
                self._cv2.line(overlay, p1, p2, color, 1, self._cv2.LINE_AA)
        for y in grid_line_positions(height, self._debug_grid_rows):
            for p1, p2 in dashed_line_segments((0, y), (width - 1, y)):
                self._cv2.line(overlay, p1, p2, color, 1, self._cv2.LINE_AA)
        self._cv2.addWeighted(overlay, 0.45, image, 0.55, 0.0, image)
        if self._debug_grid_labels_enabled:
            self._draw_debug_grid_labels(image, width, height)

    def _draw_debug_grid_labels(self, image: np.ndarray, width: int, height: int) -> None:
        font = self._cv2.FONT_HERSHEY_SIMPLEX
        scale = 0.38
        thickness = 1
        for label, origin in grid_cell_labels(width, height, self._debug_grid_cols, self._debug_grid_rows):
            self._cv2.putText(image, label, origin, font, scale, (0, 0, 0), 2, self._cv2.LINE_AA)
            self._cv2.putText(image, label, origin, font, scale, (235, 235, 235), thickness, self._cv2.LINE_AA)

    def _draw_status_panel(self, image: np.ndarray, lines: list[str], *, ok: bool) -> None:
        if not lines:
            return
        color = (20, 220, 80) if ok else (0, 120, 255)
        font = self._cv2.FONT_HERSHEY_SIMPLEX
        scale = 0.55
        thickness = 1
        sizes = [self._cv2.getTextSize(line, font, scale, thickness)[0] for line in lines]
        width = max((size[0] for size in sizes), default=0) + 24
        height = len(lines) * 24 + 18
        overlay = image.copy()
        self._cv2.rectangle(overlay, (8, 8), (8 + width, 8 + height), (0, 0, 0), -1)
        self._cv2.addWeighted(overlay, 0.55, image, 0.45, 0.0, image)

        y = 34
        for index, line in enumerate(lines):
            line_color = color if index == 0 else (255, 255, 255)
            self._cv2.putText(image, line, (20, y), font, scale, (0, 0, 0), 3, self._cv2.LINE_AA)
            self._cv2.putText(image, line, (20, y), font, scale, line_color, thickness, self._cv2.LINE_AA)
            y += 24

    def _show(self, image: np.ndarray) -> None:
        self._publish_output_image(image)
        if self._display_disabled:
            return
        try:
            if not self._window_ready:
                self._cv2.namedWindow(self._window_name, self._cv2.WINDOW_NORMAL)
                self._cv2.setMouseCallback(self._window_name, self._on_mouse_event)
                self._cv2.resizeWindow(
                    self._window_name,
                    min(int(image.shape[1]), 1280),
                    min(int(image.shape[0]), 720),
                )
                self._window_ready = True
            self._cv2.imshow(self._window_name, image)
            key = self._cv2.waitKey(1) & 0xFF
            if key == ord("c"):
                self._request_selection("", clear=True)
        except Exception as exc:
            self._display_disabled = True
            self._warn_throttled(f"RGB-D box monitor display disabled: {exc}")

    def _on_mouse_event(self, event: int, x: int, y: int, flags: int, param: object) -> None:
        del flags, param
        if event == self._cv2.EVENT_LBUTTONUP:
            label = label_at_image_point(self._latest_click_targets, int(x), int(y))
            if label:
                self._request_selection(label, clear=False)
        elif event == self._cv2.EVENT_RBUTTONUP:
            self._request_selection("", clear=True)

    def _request_selection(self, label: str, *, clear: bool) -> None:
        from voice_robot_interfaces.srv import SelectVisionPickPose  # type: ignore

        if not self._select_client.service_is_ready():
            self._warn_throttled("/vision/select_pick_pose service is not ready.")
            return
        request = SelectVisionPickPose.Request()
        request.label = label
        request.clear_selection = bool(clear)
        future = self._select_client.call_async(request)
        future.add_done_callback(self._log_selection_result)

    def _log_selection_result(self, future) -> None:
        try:
            response = future.result()
        except Exception as exc:
            self._warn_throttled(f"vision selection request failed: {exc}")
            return
        if not response.success:
            self._warn_throttled(f"vision selection rejected: {response.message}")

    def _publish_output_image(self, image: np.ndarray) -> None:
        if self._output_image_pub is None:
            return
        from sensor_msgs.msg import Image  # type: ignore

        height, width, step, data = bgr_image_msg_payload(image)
        msg = Image()
        header = self._latest_image_header
        if header is not None:
            msg.header.stamp = getattr(header, "stamp", msg.header.stamp)
            msg.header.frame_id = str(getattr(header, "frame_id", ""))
        msg.height = height
        msg.width = width
        msg.encoding = "bgr8"
        msg.is_bigendian = False
        msg.step = step
        msg.data = data
        self._output_image_pub.publish(msg)


def main(args: list[str] | None = None) -> int:
    import rclpy  # type: ignore
    from rclpy.executors import ExternalShutdownException  # type: ignore

    rclpy.init(args=args)
    node = None
    try:
        node = RgbdBoxMonitorNode()
        node.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        return 0
    except Exception as exc:
        print(f"rgbd_box_monitor failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if node is not None:
            node.destroy()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
