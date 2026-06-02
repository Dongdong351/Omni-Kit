from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

from object_detector.transforms import matrix_to_quaternion_xyzw
from object_detector.vision_config import BoxDetectorConfig, ExpectedBoxConfig, RoiConfig


@dataclass(frozen=True)
class BoxDetection:
    center_m: tuple[float, float, float]
    pick_position_m: tuple[float, float, float]
    dimensions_m: tuple[float, float, float]
    yaw_rad: float
    long_axis_yaw_rad: float
    confidence: float
    point_count: int
    pose_rotation_xyzw: tuple[float, float, float, float]
    marker_rotation_xyzw: tuple[float, float, float, float]
    yaw_source: str = "pointcloud"
    image_yaw_rad: float | None = None
    yaw_confidence: float | None = None
    image_overlap: float | None = None
    image_contour_area_px: float | None = None
    support_snapped: bool = False
    support_height_m: float = 0.0


@dataclass(frozen=True)
class DetectionResult:
    detection: BoxDetection | None
    reason: str
    input_point_count: int
    finite_point_count: int
    roi_point_count: int
    downsampled_point_count: int
    cluster_count: int
    candidate_count: int
    candidates: tuple[BoxDetection, ...] = ()
    image_assist_state: str = "disabled"


@dataclass(frozen=True)
class BoxCandidate:
    detection: BoxDetection
    points_xyz: np.ndarray


@dataclass(frozen=True)
class BoxCandidateAnalysis:
    result: DetectionResult
    candidates: tuple[BoxCandidate, ...]


def _as_xyz_array(points_xyz: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    points = np.asarray(points_xyz, dtype=np.float64)
    if points.size == 0:
        return np.empty((0, 3), dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("points_xyz must be an Nx3 array.")
    return points


def finite_xyz(points_xyz: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    points = _as_xyz_array(points_xyz)
    if len(points) == 0:
        return points
    return points[np.isfinite(points).all(axis=1)]


def filter_roi_and_table(points_xyz: np.ndarray, roi: RoiConfig, table_height_m: float, clearance_m: float) -> np.ndarray:
    if len(points_xyz) == 0:
        return points_xyz
    min_table_z = table_height_m + clearance_m
    mask = (
        (points_xyz[:, 0] >= roi.x_m[0])
        & (points_xyz[:, 0] <= roi.x_m[1])
        & (points_xyz[:, 1] >= roi.y_m[0])
        & (points_xyz[:, 1] <= roi.y_m[1])
        & (points_xyz[:, 2] >= roi.z_m[0])
        & (points_xyz[:, 2] <= roi.z_m[1])
        & (points_xyz[:, 2] > min_table_z)
    )
    return points_xyz[mask]


def voxel_downsample(points_xyz: np.ndarray, voxel_size_m: float) -> np.ndarray:
    if len(points_xyz) == 0:
        return points_xyz
    if voxel_size_m <= 0.0:
        raise ValueError("voxel_size_m must be positive.")
    voxel_keys = np.floor(points_xyz / voxel_size_m).astype(np.int64)
    _, unique_indices = np.unique(voxel_keys, axis=0, return_index=True)
    return points_xyz[np.sort(unique_indices)]


def euclidean_clusters(points_xyz: np.ndarray, tolerance_m: float) -> list[np.ndarray]:
    if tolerance_m <= 0.0:
        raise ValueError("tolerance_m must be positive.")
    if len(points_xyz) == 0:
        return []

    cell_keys = np.floor(points_xyz / tolerance_m).astype(np.int64)
    cells: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    for index, key in enumerate(cell_keys):
        cells[(int(key[0]), int(key[1]), int(key[2]))].append(index)

    neighbor_offsets = tuple(
        (dx, dy, dz)
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        for dz in (-1, 0, 1)
    )
    tolerance_sq = tolerance_m * tolerance_m
    visited = np.zeros(len(points_xyz), dtype=bool)
    clusters: list[np.ndarray] = []

    for seed_index in range(len(points_xyz)):
        if visited[seed_index]:
            continue
        visited[seed_index] = True
        queue = [seed_index]
        cluster_indices: list[int] = []

        while queue:
            current = queue.pop()
            cluster_indices.append(current)
            cx, cy, cz = (int(value) for value in cell_keys[current])
            current_point = points_xyz[current]

            for dx, dy, dz in neighbor_offsets:
                for candidate in cells.get((cx + dx, cy + dy, cz + dz), ()):
                    if visited[candidate]:
                        continue
                    delta = points_xyz[candidate] - current_point
                    if float(np.dot(delta, delta)) <= tolerance_sq:
                        visited[candidate] = True
                        queue.append(candidate)

        clusters.append(np.asarray(cluster_indices, dtype=np.int64))
    return clusters


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _normalize_axis(axis: np.ndarray) -> np.ndarray:
    normalized = axis / max(float(np.linalg.norm(axis)), 1e-12)
    if normalized[0] < 0.0 or (abs(normalized[0]) < 1e-12 and normalized[1] < 0.0):
        normalized = -normalized
    return normalized


def yaw_to_top_down_quaternion_xyzw(yaw_rad: float) -> tuple[float, float, float, float]:
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    rotation = (
        (cos_yaw, sin_yaw, 0.0),
        (sin_yaw, -cos_yaw, 0.0),
        (0.0, 0.0, -1.0),
    )
    return matrix_to_quaternion_xyzw(rotation)


def yaw_to_marker_quaternion_xyzw(yaw_rad: float) -> tuple[float, float, float, float]:
    half = 0.5 * yaw_rad
    return (0.0, 0.0, math.sin(half), math.cos(half))


def detection_with_axis_yaw(
    detection: BoxDetection,
    long_axis_yaw_rad: float,
    *,
    yaw_source: str | None = None,
    image_yaw_rad: float | None = None,
    yaw_confidence: float | None = None,
    image_overlap: float | None = None,
    image_contour_area_px: float | None = None,
) -> BoxDetection:
    pick_yaw_offset = _normalize_angle(detection.yaw_rad - detection.long_axis_yaw_rad - math.pi / 2.0)
    pick_yaw = _normalize_angle(long_axis_yaw_rad + math.pi / 2.0 + pick_yaw_offset)
    return BoxDetection(
        center_m=detection.center_m,
        pick_position_m=detection.pick_position_m,
        dimensions_m=detection.dimensions_m,
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=long_axis_yaw_rad,
        confidence=detection.confidence,
        point_count=detection.point_count,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(long_axis_yaw_rad),
        yaw_source=yaw_source if yaw_source is not None else detection.yaw_source,
        image_yaw_rad=image_yaw_rad if image_yaw_rad is not None else detection.image_yaw_rad,
        yaw_confidence=yaw_confidence if yaw_confidence is not None else detection.yaw_confidence,
        image_overlap=image_overlap if image_overlap is not None else detection.image_overlap,
        image_contour_area_px=(
            image_contour_area_px
            if image_contour_area_px is not None
            else detection.image_contour_area_px
        ),
        support_snapped=detection.support_snapped,
        support_height_m=detection.support_height_m,
    )


def _expected_box_planar_dimensions(expected_box: ExpectedBoxConfig) -> tuple[float, float]:
    return (max(expected_box.length_m, expected_box.width_m), min(expected_box.length_m, expected_box.width_m))


def _percentile_value(values: np.ndarray, ratio: float) -> float:
    if len(values) == 0:
        return 0.0
    clamped = min(max(float(ratio), 0.0), 1.0)
    index = int(round(clamped * float(len(values) - 1)))
    return float(np.partition(values, index)[index])


def _resolve_pick_top_z(observed_top_z: float, config: BoxDetectorConfig) -> tuple[float, float | None] | None:
    expected_box = config.expected_box
    support_heights = config.pick_z.support_heights_m
    if expected_box is not None and support_heights:
        candidates = tuple(
            (
                abs(observed_top_z - (config.table_height_m + support_height + expected_box.height_m)),
                support_height,
                config.table_height_m + support_height + expected_box.height_m,
            )
            for support_height in support_heights
        )
        best_delta, best_support_height, best_top_z = min(candidates, key=lambda item: item[0])
        if best_delta > config.pick_z.support_snap_tolerance_m:
            return None
        return best_top_z, best_support_height

    if (
        expected_box is not None
        and expected_box.use_known_height_for_pose
        and config.pick_z.use_expected_box_top
    ):
        return config.table_height_m + expected_box.height_m, None
    return observed_top_z, None


def _analysis_points_for_support_band(
    points_xyz: np.ndarray,
    config: BoxDetectorConfig,
    support_height_m: float | None,
) -> np.ndarray:
    expected_box = config.expected_box
    if expected_box is None or support_height_m is None or not config.pick_z.support_heights_m:
        return points_xyz

    min_z = config.table_height_m + support_height_m + config.table_clearance_m
    max_z = (
        config.table_height_m
        + support_height_m
        + expected_box.height_m
        + config.pick_z.support_snap_tolerance_m
    )
    mask = (points_xyz[:, 2] > min_z) & (points_xyz[:, 2] <= max_z)
    return points_xyz[mask]


def _matches_expected_box_prior(dimensions_m: tuple[float, float, float], expected_box: ExpectedBoxConfig) -> bool:
    observed_long_m, observed_short_m = dimensions_m[:2]
    expected_long_m, expected_short_m = _expected_box_planar_dimensions(expected_box)
    tolerance_m = expected_box.planar_tolerance_m
    matches_full_observation = (
        observed_long_m >= expected_box.min_observed_long_m
        and observed_short_m >= expected_box.min_observed_short_m
        and observed_long_m <= expected_long_m + tolerance_m
        and observed_short_m <= expected_short_m + tolerance_m
    )
    if matches_full_observation:
        return True

    partial_visibility = expected_box.partial_visibility
    if partial_visibility is None or not partial_visibility.enabled:
        return False

    return (
        observed_long_m >= partial_visibility.min_observed_long_m
        and observed_short_m >= partial_visibility.min_observed_short_m
        and observed_long_m <= expected_long_m + tolerance_m
        and observed_short_m <= expected_short_m + tolerance_m
    )


def _effective_min_cluster_points(config: BoxDetectorConfig) -> int:
    expected_box = config.expected_box
    if expected_box is None:
        return config.min_cluster_points
    partial_visibility = expected_box.partial_visibility
    if partial_visibility is None or not partial_visibility.enabled:
        return config.min_cluster_points
    return min(config.min_cluster_points, partial_visibility.min_cluster_points)


def _effective_min_planar_confidence(config: BoxDetectorConfig) -> float:
    expected_box = config.expected_box
    if expected_box is None:
        return config.min_planar_confidence
    partial_visibility = expected_box.partial_visibility
    if partial_visibility is None or not partial_visibility.enabled:
        return config.min_planar_confidence
    return min(config.min_planar_confidence, partial_visibility.min_planar_confidence)


def _apply_expected_box_prior(
    center_m: tuple[float, float, float],
    dimensions_m: tuple[float, float, float],
    config: BoxDetectorConfig,
    support_height_m: float | None = None,
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    expected_box = config.expected_box
    if expected_box is None:
        return center_m, dimensions_m
    if not _matches_expected_box_prior(dimensions_m, expected_box):
        return None

    expected_long_m, expected_short_m = _expected_box_planar_dimensions(expected_box)
    adjusted_dimensions = (expected_long_m, expected_short_m, expected_box.height_m)
    if not expected_box.use_known_height_for_pose:
        return center_m, adjusted_dimensions

    adjusted_center = (
        center_m[0],
        center_m[1],
        config.table_height_m + (support_height_m or 0.0) + expected_box.height_m * 0.5,
    )
    return adjusted_center, adjusted_dimensions


def _analyze_cluster(points_xyz: np.ndarray, config: BoxDetectorConfig) -> BoxDetection | None:
    if len(points_xyz) < 3:
        return None

    observed_top_z = _percentile_value(points_xyz[:, 2], config.pick_z.top_percentile)
    top_resolution = _resolve_pick_top_z(observed_top_z, config)
    if top_resolution is None:
        return None
    top_z, support_height_m = top_resolution

    analysis_points = _analysis_points_for_support_band(points_xyz, config, support_height_m)
    if len(analysis_points) < 3:
        return None
    if config.pick_z.support_heights_m and len(analysis_points) < _effective_min_cluster_points(config):
        return None

    xy = analysis_points[:, :2]
    xy_mean = np.mean(xy, axis=0)
    centered_xy = xy - xy_mean
    covariance = centered_xy.T @ centered_xy / max(len(analysis_points) - 1, 1)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    order = np.argsort(eigenvalues)
    small_value = float(max(eigenvalues[order[0]], 0.0))
    large_value = float(max(eigenvalues[order[1]], 0.0))
    if large_value <= 1e-12:
        return None

    confidence = (large_value - small_value) / large_value
    if confidence < _effective_min_planar_confidence(config):
        return None

    long_axis = _normalize_axis(eigenvectors[:, order[1]])
    short_axis = np.asarray((-long_axis[1], long_axis[0]), dtype=np.float64)
    long_yaw = _normalize_angle(math.atan2(float(long_axis[1]), float(long_axis[0])))
    pick_yaw = _normalize_angle(long_yaw + math.pi / 2.0 + config.gripper_yaw_offset_rad)

    long_projection = xy @ long_axis
    short_projection = xy @ short_axis
    long_min, long_max = float(np.min(long_projection)), float(np.max(long_projection))
    short_min, short_max = float(np.min(short_projection)), float(np.max(short_projection))
    z_min, z_max = float(np.min(analysis_points[:, 2])), float(np.max(analysis_points[:, 2]))

    center_xy = (
        long_axis * ((long_min + long_max) * 0.5)
        + short_axis * ((short_min + short_max) * 0.5)
    )
    center = (float(center_xy[0]), float(center_xy[1]), (z_min + z_max) * 0.5)
    dimensions = (
        max(long_max - long_min, 1e-6),
        max(short_max - short_min, 1e-6),
        max(z_max - z_min, 1e-6),
    )

    adjusted = _apply_expected_box_prior(center, dimensions, config, support_height_m)
    if adjusted is None:
        return None
    center, dimensions = adjusted
    pick_position = (float(center_xy[0]), float(center_xy[1]), top_z - config.pick_z.top_offset_m)

    return BoxDetection(
        center_m=center,
        pick_position_m=pick_position,
        dimensions_m=dimensions,
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=long_yaw,
        confidence=float(confidence),
        point_count=int(len(analysis_points)),
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(long_yaw),
        support_snapped=support_height_m is not None and bool(config.pick_z.support_heights_m),
        support_height_m=float(support_height_m) if support_height_m is not None else 0.0,
    )


def _cluster_candidates(points_xyz: np.ndarray, clusters: Iterable[np.ndarray], config: BoxDetectorConfig) -> list[BoxCandidate]:
    candidates: list[BoxCandidate] = []
    min_cluster_points = _effective_min_cluster_points(config)
    for cluster_indices in clusters:
        point_count = len(cluster_indices)
        if point_count < min_cluster_points or point_count > config.max_cluster_points:
            continue
        candidate_points = points_xyz[cluster_indices]
        detection = _analyze_cluster(candidate_points, config)
        if detection is not None:
            candidates.append(BoxCandidate(detection=detection, points_xyz=candidate_points))
    candidates.sort(
        key=lambda item: (item.detection.confidence * item.detection.point_count, item.detection.point_count),
        reverse=True,
    )
    return candidates


def _rejection_reason_for_clusters(clusters: list[np.ndarray], config: BoxDetectorConfig) -> str:
    cluster_sizes = [len(cluster_indices) for cluster_indices in clusters]
    min_cluster_points = _effective_min_cluster_points(config)
    if cluster_sizes and max(cluster_sizes) < min_cluster_points:
        return "no cluster reached min_cluster_points"
    if cluster_sizes and min(cluster_sizes) > config.max_cluster_points:
        return "all clusters exceeded max_cluster_points"
    if config.expected_box is not None:
        return "no cluster passed confidence/expected-box filters"
    return "no cluster passed size/confidence filters"


def detect_box_candidates(
    points_xyz: Sequence[Sequence[float]] | np.ndarray,
    config: BoxDetectorConfig,
) -> BoxCandidateAnalysis:
    input_points = _as_xyz_array(points_xyz)
    finite_points = finite_xyz(input_points)
    roi_points = filter_roi_and_table(
        finite_points,
        config.roi,
        config.table_height_m,
        config.table_clearance_m,
    )
    downsampled_points = voxel_downsample(roi_points, config.voxel_size_m)
    clusters = euclidean_clusters(downsampled_points, config.cluster_tolerance_m)
    candidates = _cluster_candidates(downsampled_points, clusters, config)
    detections = tuple(candidate.detection for candidate in candidates)

    if candidates:
        return BoxCandidateAnalysis(
            result=DetectionResult(
                detection=detections[0],
                reason="ok",
                input_point_count=int(len(input_points)),
                finite_point_count=int(len(finite_points)),
                roi_point_count=int(len(roi_points)),
                downsampled_point_count=int(len(downsampled_points)),
                cluster_count=len(clusters),
                candidate_count=len(candidates),
                candidates=detections,
            ),
            candidates=tuple(candidates),
        )

    if len(finite_points) == 0:
        reason = "no finite xyz points"
    elif len(roi_points) == 0:
        reason = "no points inside ROI above table"
    elif len(downsampled_points) == 0:
        reason = "no points after voxel downsample"
    elif not clusters:
        reason = "no clusters"
    else:
        reason = _rejection_reason_for_clusters(clusters, config)

    return BoxCandidateAnalysis(
        result=DetectionResult(
            detection=None,
            reason=reason,
            input_point_count=int(len(input_points)),
            finite_point_count=int(len(finite_points)),
            roi_point_count=int(len(roi_points)),
            downsampled_point_count=int(len(downsampled_points)),
            cluster_count=len(clusters),
            candidate_count=0,
            candidates=(),
        ),
        candidates=(),
    )


def detect_single_box(
    points_xyz: Sequence[Sequence[float]] | np.ndarray,
    config: BoxDetectorConfig,
) -> DetectionResult:
    return detect_box_candidates(points_xyz, config).result
