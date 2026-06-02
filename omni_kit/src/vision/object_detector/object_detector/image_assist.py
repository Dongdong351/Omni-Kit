from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import permutations
from typing import Any

import numpy as np

from object_detector.box_detector import (
    BoxCandidate,
    BoxDetection,
    DetectionResult,
    detect_box_candidates,
    detection_with_axis_yaw,
)
from object_detector.transforms import Transform
from object_detector.vision_config import (
    BoxDetectorConfig,
    ExpectedBoxConfig,
    HsvMaskConfig,
    ImageAssistConfig,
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
class ImageContourCandidate:
    mask: np.ndarray
    points_px: np.ndarray
    center_px: tuple[float, float]
    long_axis_px: tuple[float, float]
    long_px: float
    short_px: float
    area_px: float
    rectangularity: float
    aspect_ratio: float
    image_score: float


@dataclass(frozen=True)
class ProjectionOverlap:
    inside_ratio: float
    valid_count: int
    inside_count: int


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _axis_weighted_mean_rad(measurements: list[tuple[float, float]]) -> float:
    sin_sum = 0.0
    cos_sum = 0.0
    for angle_rad, weight in measurements:
        if weight <= 0.0:
            continue
        sin_sum += weight * math.sin(2.0 * angle_rad)
        cos_sum += weight * math.cos(2.0 * angle_rad)
    if abs(sin_sum) <= 1e-12 and abs(cos_sum) <= 1e-12:
        return 0.0
    return _normalize_angle(0.5 * math.atan2(sin_sum, cos_sum))


def _axis_vector_confidence(measurements: list[tuple[float, float]]) -> float | None:
    total_weight = sum(max(weight, 0.0) for _, weight in measurements)
    if total_weight <= 0.0:
        return None
    sin_sum = 0.0
    cos_sum = 0.0
    for angle_rad, weight in measurements:
        if weight <= 0.0:
            continue
        sin_sum += weight * math.sin(2.0 * angle_rad)
        cos_sum += weight * math.cos(2.0 * angle_rad)
    return min(math.sqrt(sin_sum * sin_sum + cos_sum * cos_sum) / total_weight, 1.0)


def _clamp01(value: float) -> float:
    return max(0.0, min(float(value), 1.0))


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


def _mask_for_hsv_range(hsv_image: np.ndarray, mask_config: HsvMaskConfig) -> np.ndarray:
    import cv2  # type: ignore

    lower = np.asarray(mask_config.lower, dtype=np.uint8)
    upper = np.asarray(mask_config.upper, dtype=np.uint8)
    if lower[0] <= upper[0]:
        return cv2.inRange(hsv_image, lower, upper)

    lower_a = lower.copy()
    upper_a = upper.copy()
    upper_a[0] = 179
    lower_b = lower.copy()
    upper_b = upper.copy()
    lower_b[0] = 0
    return cv2.bitwise_or(
        cv2.inRange(hsv_image, lower_a, upper_a),
        cv2.inRange(hsv_image, lower_b, upper_b),
    )


def _expected_aspect_ratio(expected_box: ExpectedBoxConfig | None) -> float | None:
    if expected_box is None:
        return None
    short_side = max(min(expected_box.length_m, expected_box.width_m), 1e-9)
    return max(expected_box.length_m, expected_box.width_m) / short_side


def _aspect_score(aspect_ratio: float, expected_aspect: float | None) -> float:
    if expected_aspect is None:
        return 1.0
    sigma = max(expected_aspect * 0.5, 0.5)
    return math.exp(-0.5 * ((aspect_ratio - expected_aspect) / sigma) ** 2)


def detect_image_contours(
    image_bgr: np.ndarray,
    image_config: ImageAssistConfig,
    *,
    expected_box: ExpectedBoxConfig | None = None,
) -> tuple[np.ndarray, tuple[ImageContourCandidate, ...]]:
    import cv2  # type: ignore

    if image_bgr.size == 0:
        return np.empty((0, 0), dtype=np.uint8), ()

    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
    for mask_config in image_config.hsv_masks:
        mask = cv2.bitwise_or(mask, _mask_for_hsv_range(hsv, mask_config))

    kernel_px = max(int(image_config.morph_kernel_px), 1)
    if kernel_px > 1:
        kernel = np.ones((kernel_px, kernel_px), dtype=np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    expected_aspect = _expected_aspect_ratio(expected_box)
    candidates: list[ImageContourCandidate] = []
    for contour in contours:
        area_px = float(cv2.contourArea(contour))
        if area_px < image_config.min_contour_area_px:
            continue
        rect = cv2.minAreaRect(contour)
        (center_u, center_v), (width_px, height_px), _ = rect
        long_px = max(float(width_px), float(height_px))
        short_px = min(float(width_px), float(height_px))
        if long_px <= 1.0 or short_px <= 1.0:
            continue

        box = cv2.boxPoints(rect).astype(np.float64)
        edge_vectors = np.roll(box, -1, axis=0) - box
        edge_lengths = np.linalg.norm(edge_vectors, axis=1)
        long_axis = edge_vectors[int(np.argmax(edge_lengths))]
        long_norm = max(float(np.linalg.norm(long_axis)), 1e-9)
        long_axis = long_axis / long_norm

        rect_area = max(long_px * short_px, 1e-9)
        rectangularity = _clamp01(area_px / rect_area)
        aspect_ratio = long_px / max(short_px, 1e-9)
        area_score = _clamp01(area_px / max(image_config.min_contour_area_px * 4.0, 1.0))
        image_score = (
            0.45 * rectangularity
            + 0.35 * area_score
            + 0.20 * _aspect_score(aspect_ratio, expected_aspect)
        )

        contour_mask = np.zeros(mask.shape, dtype=np.uint8)
        cv2.drawContours(contour_mask, [contour], -1, 255, thickness=-1)
        candidates.append(
            ImageContourCandidate(
                mask=contour_mask,
                points_px=contour.reshape((-1, 2)).astype(np.float64),
                center_px=(float(center_u), float(center_v)),
                long_axis_px=(float(long_axis[0]), float(long_axis[1])),
                long_px=long_px,
                short_px=short_px,
                area_px=area_px,
                rectangularity=rectangularity,
                aspect_ratio=aspect_ratio,
                image_score=float(image_score),
            )
        )

    candidates.sort(key=lambda item: (item.image_score, item.area_px), reverse=True)
    return mask, tuple(candidates)


def _points_base_to_camera(points_base: np.ndarray, base_to_camera: Transform) -> np.ndarray:
    points = np.asarray(points_base, dtype=np.float64)
    if len(points) == 0:
        return np.empty((0, 3), dtype=np.float64)
    rotation = np.asarray(base_to_camera.rotation, dtype=np.float64)
    translation = np.asarray(base_to_camera.translation, dtype=np.float64)
    return points @ rotation.T + translation


def _project_base_points(
    points_base: np.ndarray,
    camera_model: CameraModel,
    base_to_camera: Transform,
) -> tuple[np.ndarray, np.ndarray]:
    points_camera = _points_base_to_camera(points_base, base_to_camera)
    pixels, valid = project_camera_points(points_camera, camera_model)
    in_bounds = (
        valid
        & (pixels[:, 0] >= 0.0)
        & (pixels[:, 0] < camera_model.width)
        & (pixels[:, 1] >= 0.0)
        & (pixels[:, 1] < camera_model.height)
    )
    return pixels, in_bounds


def projection_overlap(
    points_base: np.ndarray,
    contour: ImageContourCandidate,
    camera_model: CameraModel,
    base_to_camera: Transform,
) -> ProjectionOverlap:
    if len(points_base) == 0:
        return ProjectionOverlap(inside_ratio=0.0, valid_count=0, inside_count=0)
    pixels, valid = _project_base_points(points_base, camera_model, base_to_camera)
    valid_pixels = pixels[valid]
    if len(valid_pixels) == 0:
        return ProjectionOverlap(inside_ratio=0.0, valid_count=0, inside_count=0)

    cols = np.clip(np.rint(valid_pixels[:, 0]).astype(np.int64), 0, camera_model.width - 1)
    rows = np.clip(np.rint(valid_pixels[:, 1]).astype(np.int64), 0, camera_model.height - 1)
    inside = contour.mask[rows, cols] > 0
    inside_count = int(np.count_nonzero(inside))
    valid_count = int(len(valid_pixels))
    return ProjectionOverlap(
        inside_ratio=inside_count / max(valid_count, 1),
        valid_count=valid_count,
        inside_count=inside_count,
    )


def image_mask_points(
    points_base: np.ndarray,
    mask: np.ndarray,
    camera_model: CameraModel,
    base_to_camera: Transform,
) -> np.ndarray:
    if len(points_base) == 0 or mask.size == 0:
        return np.empty((0, 3), dtype=np.float64)
    pixels, valid = _project_base_points(points_base, camera_model, base_to_camera)
    valid_indices = np.nonzero(valid)[0]
    if len(valid_indices) == 0:
        return np.empty((0, 3), dtype=np.float64)
    valid_pixels = pixels[valid_indices]
    cols = np.clip(np.rint(valid_pixels[:, 0]).astype(np.int64), 0, camera_model.width - 1)
    rows = np.clip(np.rint(valid_pixels[:, 1]).astype(np.int64), 0, camera_model.height - 1)
    selected = mask[rows, cols] > 0
    return points_base[valid_indices[selected]]


def contour_yaw_in_base(
    contour: ImageContourCandidate,
    camera_model: CameraModel,
    camera_to_base: Transform,
    plane_z_m: float,
) -> float | None:
    center_u, center_v = contour.center_px
    axis_u, axis_v = contour.long_axis_px
    half_len = max(contour.long_px * 0.5, 1.0)
    endpoints = (
        (center_u - axis_u * half_len, center_v - axis_v * half_len),
        (center_u + axis_u * half_len, center_v + axis_v * half_len),
    )

    origin_base = np.asarray(camera_to_base.translation, dtype=np.float64)
    rotation = np.asarray(camera_to_base.rotation, dtype=np.float64)
    base_points: list[np.ndarray] = []
    for u, v in endpoints:
        ray_camera = np.asarray(
            [
                (u - camera_model.cx) / camera_model.fx,
                (v - camera_model.cy) / camera_model.fy,
                1.0,
            ],
            dtype=np.float64,
        )
        ray_base = rotation @ ray_camera
        if abs(float(ray_base[2])) <= 1e-9:
            return None
        scale = (plane_z_m - origin_base[2]) / float(ray_base[2])
        if scale <= 0.0:
            return None
        base_points.append(origin_base + ray_base * scale)

    delta = base_points[1] - base_points[0]
    if np.linalg.norm(delta[:2]) <= 1e-9:
        return None
    return _normalize_angle(math.atan2(float(delta[1]), float(delta[0])))


def _camera_matrix(camera_model: CameraModel) -> np.ndarray:
    return np.asarray(
        [
            [camera_model.fx, 0.0, camera_model.cx],
            [0.0, camera_model.fy, camera_model.cy],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _expected_box_object_top_corners(expected_box: ExpectedBoxConfig) -> np.ndarray:
    long_m = max(expected_box.length_m, expected_box.width_m)
    short_m = min(expected_box.length_m, expected_box.width_m)
    z_m = expected_box.height_m * 0.5
    return np.asarray(
        [
            (-long_m * 0.5, -short_m * 0.5, z_m),
            (long_m * 0.5, -short_m * 0.5, z_m),
            (long_m * 0.5, short_m * 0.5, z_m),
            (-long_m * 0.5, short_m * 0.5, z_m),
        ],
        dtype=np.float64,
    )


def _expected_box_base_top_corners(
    detection: BoxDetection,
    expected_box: ExpectedBoxConfig,
) -> np.ndarray:
    object_points = _expected_box_object_top_corners(expected_box)
    center = np.asarray(detection.center_m, dtype=np.float64)
    long_axis = np.asarray(
        [math.cos(detection.long_axis_yaw_rad), math.sin(detection.long_axis_yaw_rad), 0.0],
        dtype=np.float64,
    )
    short_axis = np.asarray([-long_axis[1], long_axis[0], 0.0], dtype=np.float64)
    top_z = center[2] + expected_box.height_m * 0.5

    corners: list[np.ndarray] = []
    for x_m, y_m, _ in object_points:
        point = center + long_axis * float(x_m) + short_axis * float(y_m)
        point[2] = top_z
        corners.append(point)
    return np.asarray(corners, dtype=np.float64)


def _contour_min_area_rect_points(contour: ImageContourCandidate) -> np.ndarray | None:
    import cv2  # type: ignore

    points = np.asarray(contour.points_px, dtype=np.float32)
    if points.ndim != 2 or points.shape[0] < 4 or points.shape[1] != 2:
        return None
    rect = cv2.minAreaRect(points.reshape((-1, 1, 2)))
    return cv2.boxPoints(rect).astype(np.float64)


def _nearest_axis_yaw(yaw_rad: float, reference_yaw_rad: float) -> float:
    candidates = (
        yaw_rad,
        yaw_rad + math.pi,
        yaw_rad - math.pi,
    )
    return _normalize_angle(
        min(candidates, key=lambda candidate: abs(_normalize_angle(candidate - reference_yaw_rad)))
    )


def pnp_correct_detection(
    detection: BoxDetection,
    contour: ImageContourCandidate | None,
    overlap: ProjectionOverlap | None,
    camera_model: CameraModel,
    base_to_camera: Transform,
    detector_config: BoxDetectorConfig,
    image_config: ImageAssistConfig,
) -> BoxDetection:
    expected_box = detector_config.expected_box
    pnp_config = image_config.pnp_correction
    if (
        expected_box is None
        or not pnp_config.enabled
        or contour is None
        or pnp_config.replacement_policy != "aggressive"
    ):
        return detection

    projected_corners, valid = _project_base_points(
        _expected_box_base_top_corners(detection, expected_box),
        camera_model,
        base_to_camera,
    )
    if not bool(np.all(valid)):
        return detection

    rect_points = _contour_min_area_rect_points(contour)
    if rect_points is None:
        return detection
    import cv2  # type: ignore

    object_points = _expected_box_object_top_corners(expected_box)
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)
    flag = getattr(cv2, "SOLVEPNP_IPPE", cv2.SOLVEPNP_ITERATIVE)
    camera_to_base = base_to_camera.inverse()
    camera_to_base_rotation = np.asarray(camera_to_base.rotation, dtype=np.float64)
    best_solution: tuple[float, float, np.ndarray, float, float] | None = None
    for order in permutations(range(4)):
        image_points = rect_points[list(order)].astype(np.float64)
        try:
            ok, rvec, tvec, inliers = cv2.solvePnPRansac(
                object_points,
                image_points,
                _camera_matrix(camera_model),
                dist_coeffs,
                iterationsCount=int(pnp_config.iterations_count),
                reprojectionError=float(pnp_config.ransac_reprojection_error_px),
                confidence=float(pnp_config.confidence),
                flags=flag,
            )
        except cv2.error:
            continue
        if not ok:
            continue

        inlier_count = int(len(inliers)) if inliers is not None else len(object_points)
        if inlier_count < pnp_config.min_inliers:
            continue

        tvec_flat = np.asarray(tvec, dtype=np.float64).reshape(3)
        if not np.isfinite(tvec_flat).all() or tvec_flat[2] <= 1e-6:
            continue

        rotation_object_to_camera, _ = cv2.Rodrigues(rvec)
        if not np.isfinite(rotation_object_to_camera).all():
            continue

        top_normal_base = camera_to_base_rotation @ rotation_object_to_camera[:, 2]
        if not np.isfinite(top_normal_base).all() or float(top_normal_base[2]) <= 0.0:
            continue

        center_base = np.asarray(camera_to_base.transform_point(tvec_flat), dtype=np.float64)
        if not np.isfinite(center_base).all():
            continue

        long_axis_base = camera_to_base_rotation @ rotation_object_to_camera[:, 0]
        if not np.isfinite(long_axis_base).all() or np.linalg.norm(long_axis_base[:2]) <= 1e-9:
            continue

        projected, _ = cv2.projectPoints(
            object_points,
            rvec,
            tvec,
            _camera_matrix(camera_model),
            dist_coeffs,
        )
        reprojection_delta = projected.reshape((-1, 2)) - image_points
        reprojection_rmse = math.sqrt(float(np.mean(np.sum(reprojection_delta * reprojection_delta, axis=1))))
        pnp_long_yaw = _nearest_axis_yaw(
            math.atan2(float(long_axis_base[1]), float(long_axis_base[0])),
            detection.long_axis_yaw_rad,
        )
        center_z_delta = abs(float(center_base[2]) - float(detection.center_m[2]))
        if best_solution is None or (center_z_delta, reprojection_rmse) < (best_solution[0], best_solution[1]):
            best_solution = (
                center_z_delta,
                reprojection_rmse,
                center_base,
                pnp_long_yaw,
                _clamp01(inlier_count / max(len(object_points), 1)),
            )

    if best_solution is None:
        return detection

    _, reprojection_rmse, center_base, pnp_long_yaw, inlier_score = best_solution
    reprojection_score = _clamp01(
        1.0 - reprojection_rmse / max(float(pnp_config.ransac_reprojection_error_px), 1e-9)
    )
    yaw_confidence = reprojection_score * inlier_score

    corrected = detection_with_axis_yaw(
        detection,
        pnp_long_yaw,
        yaw_source="pointcloud+image+pnp",
        image_yaw_rad=pnp_long_yaw,
        yaw_confidence=yaw_confidence,
        image_overlap=overlap.inside_ratio if overlap is not None else detection.image_overlap,
        image_contour_area_px=contour.area_px,
    )
    return replace(
        corrected,
        center_m=(float(center_base[0]), float(center_base[1]), detection.center_m[2]),
        pick_position_m=(
            float(center_base[0]),
            float(center_base[1]),
            detection.pick_position_m[2],
        ),
    )


def _point_count_score(detection: BoxDetection, detector_config: BoxDetectorConfig) -> float:
    target = max(detector_config.min_cluster_points * 4.0, 1.0)
    return _clamp01(detection.point_count / target)


def _geometry_score(detection: BoxDetection, detector_config: BoxDetectorConfig) -> float:
    point_score = _point_count_score(detection, detector_config)
    pca_score = _clamp01(detection.confidence)
    expected_box_score = 1.0 if detector_config.expected_box is not None else 0.8
    return 0.45 * expected_box_score + 0.35 * pca_score + 0.20 * point_score


def _candidate_score(
    candidate: BoxCandidate,
    contour: ImageContourCandidate | None,
    overlap: ProjectionOverlap | None,
    detector_config: BoxDetectorConfig,
    *,
    image_available: bool,
) -> float:
    geometry = _geometry_score(candidate.detection, detector_config)
    if not image_available or contour is None or overlap is None:
        return geometry
    return 0.50 * geometry + 0.30 * overlap.inside_ratio + 0.20 * contour.image_score


def _center_distance_m(left: BoxDetection, right: BoxDetection) -> float:
    return math.sqrt(
        (left.center_m[0] - right.center_m[0]) ** 2
        + (left.center_m[1] - right.center_m[1]) ** 2
        + (left.center_m[2] - right.center_m[2]) ** 2
    )


def _dedupe_scored_candidates(
    scored: list[tuple[float, BoxCandidate, ImageContourCandidate | None, ProjectionOverlap | None, str]],
    *,
    center_tolerance_m: float = 0.015,
) -> list[tuple[float, BoxCandidate, ImageContourCandidate | None, ProjectionOverlap | None, str]]:
    deduped: list[tuple[float, BoxCandidate, ImageContourCandidate | None, ProjectionOverlap | None, str]] = []
    for item in scored:
        candidate = item[1]
        if any(
            _center_distance_m(candidate.detection, existing[1].detection) <= center_tolerance_m
            for existing in deduped
        ):
            continue
        deduped.append(item)
    return deduped


def _result_with_image_state(result: DetectionResult, state: str) -> DetectionResult:
    return DetectionResult(
        detection=result.detection,
        reason=result.reason,
        input_point_count=result.input_point_count,
        finite_point_count=result.finite_point_count,
        roi_point_count=result.roi_point_count,
        downsampled_point_count=result.downsampled_point_count,
        cluster_count=result.cluster_count,
        candidate_count=result.candidate_count,
        candidates=result.candidates,
        image_assist_state=state,
    )


def fuse_detection_yaw(
    detection: BoxDetection,
    image_yaw_rad: float | None,
    contour: ImageContourCandidate | None,
    overlap: ProjectionOverlap | None,
    detector_config: BoxDetectorConfig,
    image_config: ImageAssistConfig,
) -> BoxDetection:
    point_weight = _clamp01(detection.confidence) * _point_count_score(detection, detector_config)
    image_weight = 0.0
    if (
        image_config.yaw_fusion.enabled
        and image_yaw_rad is not None
        and contour is not None
        and overlap is not None
        and overlap.valid_count > 0
    ):
        image_weight = (
            contour.image_score
            * overlap.inside_ratio
            * max(image_config.yaw_fusion.image_yaw_weight, 0.0)
        )

    if image_weight <= 0.0:
        return detection_with_axis_yaw(
            detection,
            detection.long_axis_yaw_rad,
            yaw_source="pointcloud",
            yaw_confidence=1.0 if point_weight > 0.0 else None,
        )

    measurements = [
        (detection.long_axis_yaw_rad, point_weight),
        (image_yaw_rad, image_weight),
    ]
    fused_yaw = _axis_weighted_mean_rad(measurements)
    yaw_confidence = _axis_vector_confidence(measurements)
    return detection_with_axis_yaw(
        detection,
        fused_yaw,
        yaw_source="pointcloud+image",
        image_yaw_rad=image_yaw_rad,
        yaw_confidence=yaw_confidence,
        image_overlap=overlap.inside_ratio,
        image_contour_area_px=contour.area_px,
    )


def detect_single_box_with_image_assist(
    points_base: np.ndarray,
    detector_config: BoxDetectorConfig,
    image_config: ImageAssistConfig | None,
    *,
    image_bgr: np.ndarray | None,
    camera_model: CameraModel | None,
    base_to_camera: Transform | None,
) -> DetectionResult:
    base_analysis = detect_box_candidates(points_base, detector_config)
    if image_config is None or not image_config.enabled:
        return base_analysis.result
    if image_bgr is None or camera_model is None or base_to_camera is None:
        return _result_with_image_state(base_analysis.result, "image_unavailable")

    mask, contours = detect_image_contours(
        image_bgr,
        image_config,
        expected_box=detector_config.expected_box,
    )
    if not contours:
        return _result_with_image_state(base_analysis.result, "mask_miss")

    scored: list[tuple[float, BoxCandidate, ImageContourCandidate | None, ProjectionOverlap | None, str]] = []
    for candidate in base_analysis.candidates:
        best_contour: ImageContourCandidate | None = None
        best_overlap: ProjectionOverlap | None = None
        best_evidence = 0.0
        best_score = _candidate_score(
            candidate,
            None,
            None,
            detector_config,
            image_available=False,
        )
        for contour in contours:
            overlap = projection_overlap(candidate.points_xyz, contour, camera_model, base_to_camera)
            evidence = overlap.inside_ratio * contour.image_score
            if evidence > best_evidence:
                best_evidence = evidence
                best_contour = contour
                best_overlap = overlap
            score = _candidate_score(
                candidate,
                contour,
                overlap,
                detector_config,
                image_available=True,
            )
            if score > best_score:
                best_score = score
        scored.append((best_score, candidate, best_contour, best_overlap, "point"))

    for contour in contours:
        contour_points = image_mask_points(points_base, contour.mask, camera_model, base_to_camera)
        if len(contour_points) == 0:
            continue
        contour_analysis = detect_box_candidates(contour_points, detector_config)
        for candidate in contour_analysis.candidates:
            overlap = projection_overlap(candidate.points_xyz, contour, camera_model, base_to_camera)
            score = _candidate_score(
                candidate,
                contour,
                overlap,
                detector_config,
                image_available=True,
            )
            scored.append((score, candidate, contour, overlap, "masked"))

    if not scored:
        return DetectionResult(
            detection=None,
            reason=base_analysis.result.reason,
            input_point_count=base_analysis.result.input_point_count,
            finite_point_count=base_analysis.result.finite_point_count,
            roi_point_count=base_analysis.result.roi_point_count,
            downsampled_point_count=base_analysis.result.downsampled_point_count,
            cluster_count=base_analysis.result.cluster_count,
            candidate_count=0,
            candidates=(),
            image_assist_state="mask_no_geometry",
        )

    scored.sort(key=lambda item: item[0], reverse=True)
    scored = _dedupe_scored_candidates(scored)
    corrected: list[tuple[float, BoxDetection, str]] = []
    camera_to_base = base_to_camera.inverse()
    for score, candidate, contour, overlap, source in scored:
        image_yaw_rad = None
        if contour is not None:
            image_yaw_rad = contour_yaw_in_base(
                contour,
                camera_model,
                camera_to_base,
                candidate.detection.center_m[2],
            )
        fused_detection = fuse_detection_yaw(
            candidate.detection,
            image_yaw_rad,
            contour,
            overlap,
            detector_config,
            image_config,
        )
        corrected_detection = pnp_correct_detection(
            fused_detection,
            contour,
            overlap,
            camera_model,
            base_to_camera,
            detector_config,
            image_config,
        )
        corrected.append((score, corrected_detection, source))

    _, detection, source = corrected[0]
    if detection.yaw_source == "pointcloud+image+pnp":
        state = f"pnp_{source}"
    elif detection.yaw_source == "pointcloud+image":
        state = f"fused_{source}"
    else:
        state = f"selected_{source}"
    detections = tuple(item[1] for item in corrected)
    return DetectionResult(
        detection=detection,
        reason="ok",
        input_point_count=base_analysis.result.input_point_count,
        finite_point_count=base_analysis.result.finite_point_count,
        roi_point_count=base_analysis.result.roi_point_count,
        downsampled_point_count=base_analysis.result.downsampled_point_count,
        cluster_count=base_analysis.result.cluster_count,
        candidate_count=len(scored),
        candidates=detections,
        image_assist_state=state,
    )
