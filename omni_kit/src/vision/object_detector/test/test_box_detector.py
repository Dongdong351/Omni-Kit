from __future__ import annotations

import math

import numpy as np
import pytest

from object_detector.box_detector import (
    detect_single_box,
    filter_roi_and_table,
    voxel_downsample,
    yaw_to_top_down_quaternion_xyzw,
)
from object_detector.vision_config import (
    BoxDetectorConfig,
    ExpectedBoxConfig,
    PartialVisibilityConfig,
    PickZConfig,
    RoiConfig,
)


def _detector_config(**overrides) -> BoxDetectorConfig:
    values = {
        "pick_pose_topic": "/vision/pick_pose",
        "debug_markers_topic": "/vision/pick_debug_markers",
        "roi": RoiConfig(x_m=(-0.7, 0.7), y_m=(-0.7, 0.7), z_m=(0.0, 1.2)),
        "table_height_m": 0.0,
        "table_clearance_m": 0.01,
        "voxel_size_m": 0.002,
        "cluster_tolerance_m": 0.035,
        "min_cluster_points": 30,
        "max_cluster_points": 10000,
        "min_planar_confidence": 0.35,
        "gripper_yaw_offset_rad": 0.0,
        "tf_timeout_sec": 0.2,
        "pick_z": PickZConfig(top_offset_m=0.010, top_percentile=0.95, use_expected_box_top=True),
    }
    values.update(overrides)
    return BoxDetectorConfig(**values)


def _expected_box_config(**overrides) -> ExpectedBoxConfig:
    values = {
        "length_m": 0.06,
        "width_m": 0.04,
        "height_m": 0.02,
        "planar_tolerance_m": 0.025,
        "min_observed_long_m": 0.035,
        "min_observed_short_m": 0.015,
        "use_known_height_for_pose": True,
    }
    values.update(overrides)
    return ExpectedBoxConfig(**values)


def _support_snap_pick_z_config() -> PickZConfig:
    return PickZConfig(
        top_offset_m=0.010,
        top_percentile=0.95,
        use_expected_box_top=False,
        support_heights_m=(0.0, 0.016),
        support_snap_tolerance_m=0.006,
    )


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _axis_delta(a_rad: float, b_rad: float) -> float:
    return min(
        abs(_normalize_angle(a_rad - b_rad)),
        abs(_normalize_angle(a_rad - b_rad + math.pi)),
        abs(_normalize_angle(a_rad - b_rad - math.pi)),
    )


def _rotated_box_points(
    *,
    center: tuple[float, float, float],
    length_m: float,
    width_m: float,
    height_m: float,
    yaw_rad: float,
) -> np.ndarray:
    xs = np.linspace(-length_m * 0.5, length_m * 0.5, 24)
    ys = np.linspace(-width_m * 0.5, width_m * 0.5, 10)
    zs = np.linspace(-height_m * 0.5, height_m * 0.5, 4)
    local_points = np.asarray([(x, y, z) for x in xs for y in ys for z in zs], dtype=np.float64)
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    rotation = np.asarray(
        [
            [cos_yaw, -sin_yaw, 0.0],
            [sin_yaw, cos_yaw, 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return local_points @ rotation.T + np.asarray(center, dtype=np.float64)


def _partial_top_box_points(
    *,
    center_xy: tuple[float, float],
    observed_length_m: float,
    observed_width_m: float,
    z_m: float,
    yaw_rad: float,
    x_count: int = 20,
    y_count: int = 5,
) -> np.ndarray:
    xs = np.linspace(-observed_length_m * 0.5, observed_length_m * 0.5, x_count)
    ys = np.linspace(-observed_width_m * 0.5, observed_width_m * 0.5, y_count)
    local_points = np.asarray([(x, y, z_m) for x in xs for y in ys], dtype=np.float64)
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    rotation = np.asarray(
        [
            [cos_yaw, -sin_yaw, 0.0],
            [sin_yaw, cos_yaw, 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    translated = local_points @ rotation.T
    translated[:, 0] += center_xy[0]
    translated[:, 1] += center_xy[1]
    return translated


def test_detect_single_rotated_box_outputs_short_axis_grasp_yaw():
    yaw = math.radians(30.0)
    points = _rotated_box_points(
        center=(-0.42, -0.46, 0.07),
        length_m=0.16,
        width_m=0.06,
        height_m=0.08,
        yaw_rad=yaw,
    )

    result = detect_single_box(points, _detector_config())

    assert result.detection is not None
    detection = result.detection
    assert result.reason == "ok"
    assert detection.center_m == pytest.approx((-0.42, -0.46, 0.07), abs=0.003)
    assert detection.pick_position_m == pytest.approx((-0.42, -0.46, 0.10), abs=0.003)
    assert detection.dimensions_m == pytest.approx((0.16, 0.06, 0.08), abs=0.006)
    assert _axis_delta(detection.long_axis_yaw_rad, yaw) < math.radians(3.0)
    assert abs(_normalize_angle(detection.yaw_rad - (yaw + math.pi / 2.0))) < math.radians(3.0)
    assert detection.confidence > 0.7


def test_detect_single_box_outputs_raw_short_axis_pick_pose_yaw():
    raw_pick_yaw = math.radians(47.862208)
    long_axis_yaw = raw_pick_yaw - math.pi / 2.0
    points = _rotated_box_points(
        center=(0.45, 0.01, 0.01),
        length_m=0.16,
        width_m=0.06,
        height_m=0.02,
        yaw_rad=long_axis_yaw,
    )

    result = detect_single_box(points, _detector_config())

    assert result.detection is not None
    detection = result.detection
    assert _axis_delta(detection.long_axis_yaw_rad, long_axis_yaw) < math.radians(3.0)
    assert detection.yaw_rad == pytest.approx(
        _normalize_angle(raw_pick_yaw),
        abs=math.radians(3.0),
    )
    assert detection.pose_rotation_xyzw == pytest.approx(
        (0.9140338824, 0.4056378456, 0.0, 0.0),
        abs=1e-6,
    )


def test_detect_single_box_rejects_table_only_cloud():
    table_points = np.asarray(
        [(x, y, 0.0) for x in np.linspace(-0.2, 0.2, 20) for y in np.linspace(-0.2, 0.2, 20)],
        dtype=np.float64,
    )

    result = detect_single_box(table_points, _detector_config())

    assert result.detection is None
    assert result.reason == "no points inside ROI above table"
    assert result.roi_point_count == 0


def test_detect_single_box_rejects_low_planar_confidence_square_cluster():
    points = _rotated_box_points(
        center=(0.1, 0.1, 0.08),
        length_m=0.08,
        width_m=0.08,
        height_m=0.05,
        yaw_rad=0.0,
    )

    result = detect_single_box(points, _detector_config(min_planar_confidence=0.5))

    assert result.detection is None
    assert result.reason == "no cluster passed size/confidence filters"
    assert result.cluster_count >= 1


def test_detect_single_box_accepts_sparse_expected_field_box_prior():
    yaw = math.radians(15.0)
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0155,
        yaw_rad=yaw,
    )
    config = _detector_config(
        min_cluster_points=30,
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
        ),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m[0:2] == pytest.approx((0.52, 0.08), abs=0.003)
    assert detection.center_m[2] == pytest.approx(0.01)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.01), abs=0.003)
    assert detection.dimensions_m == pytest.approx((0.06, 0.04, 0.02), abs=0.001)
    assert _axis_delta(detection.long_axis_yaw_rad, yaw) < math.radians(4.0)


def test_detect_single_box_uses_expected_top_surface_minus_configured_pick_offset():
    yaw = math.radians(15.0)
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0155,
        yaw_rad=yaw,
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=PickZConfig(top_offset_m=0.005, top_percentile=0.95, use_expected_box_top=True),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m == pytest.approx((0.52, 0.08, 0.01), abs=0.003)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.015), abs=0.003)
    assert detection.support_snapped is False


def test_detect_single_box_can_use_observed_top_surface_for_pick_z():
    yaw = math.radians(15.0)
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0155,
        yaw_rad=yaw,
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=PickZConfig(top_offset_m=0.005, top_percentile=0.95, use_expected_box_top=False),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m == pytest.approx((0.52, 0.08, 0.01), abs=0.003)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.0105), abs=0.003)
    assert detection.support_snapped is False


def test_detect_single_box_keeps_observed_16mm_top_surface_for_pick_z():
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.016,
        yaw_rad=math.radians(15.0),
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=PickZConfig(top_offset_m=0.010, top_percentile=0.95, use_expected_box_top=False),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.006), abs=0.001)


def test_detect_single_box_snaps_table_support_pick_z_and_marker_center():
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0205,
        yaw_rad=math.radians(15.0),
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=_support_snap_pick_z_config(),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m == pytest.approx((0.52, 0.08, 0.010), abs=0.001)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.010), abs=0.001)
    assert detection.support_snapped is True
    assert detection.support_height_m == pytest.approx(0.0, abs=1e-9)


def test_detect_single_box_snaps_jig_support_pick_z_and_marker_center():
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0355,
        yaw_rad=math.radians(15.0),
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=_support_snap_pick_z_config(),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m == pytest.approx((0.52, 0.08, 0.026), abs=0.001)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.026), abs=0.001)
    assert detection.support_snapped is True
    assert detection.support_height_m == pytest.approx(0.016, abs=1e-9)


def test_detect_single_box_uses_support_band_for_jig_xy_yaw():
    box_yaw = math.radians(25.0)
    jig_yaw = math.radians(-35.0)
    box_points = _rotated_box_points(
        center=(0.52, 0.08, 0.026),
        length_m=0.06,
        width_m=0.04,
        height_m=0.02,
        yaw_rad=box_yaw,
    )
    jig_points = _rotated_box_points(
        center=(0.52, 0.08, 0.008),
        length_m=0.16,
        width_m=0.03,
        height_m=0.016,
        yaw_rad=jig_yaw,
    )
    points = np.vstack((box_points, jig_points))
    config = _detector_config(
        min_cluster_points=30,
        pick_z=_support_snap_pick_z_config(),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert detection.center_m[0:2] == pytest.approx((0.52, 0.08), abs=0.003)
    assert detection.center_m[2] == pytest.approx(0.026, abs=0.001)
    assert detection.pick_position_m == pytest.approx((0.52, 0.08, 0.026), abs=0.001)
    assert detection.support_snapped is True
    assert detection.support_height_m == pytest.approx(0.016, abs=1e-9)
    assert detection.point_count < result.downsampled_point_count
    assert _axis_delta(detection.long_axis_yaw_rad, box_yaw) < math.radians(4.0)


def test_detect_single_box_rejects_top_z_between_known_support_heights():
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.028,
        yaw_rad=math.radians(15.0),
    )
    config = _detector_config(
        min_cluster_points=30,
        pick_z=_support_snap_pick_z_config(),
        expected_box=_expected_box_config(),
    )

    result = detect_single_box(points, config)

    assert result.detection is None
    assert result.reason == "no cluster passed confidence/expected-box filters"


def test_detect_single_box_rejects_expected_box_prior_mismatch():
    points = _rotated_box_points(
        center=(0.1, 0.1, 0.04),
        length_m=0.14,
        width_m=0.07,
        height_m=0.03,
        yaw_rad=0.0,
    )
    config = _detector_config(
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
        ),
    )

    result = detect_single_box(points, config)

    assert result.detection is None
    assert result.reason == "no cluster passed confidence/expected-box filters"


def test_detect_single_box_accepts_sparse_partial_visibility_expected_box():
    yaw = math.radians(-25.0)
    points = _partial_top_box_points(
        center_xy=(0.58, -0.33),
        observed_length_m=0.028,
        observed_width_m=0.011,
        z_m=0.0155,
        yaw_rad=yaw,
        x_count=8,
        y_count=2,
    )
    config = _detector_config(
        min_cluster_points=30,
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
            partial_visibility=PartialVisibilityConfig(
                enabled=True,
                min_cluster_points=10,
                min_observed_long_m=0.025,
                min_observed_short_m=0.010,
                min_planar_confidence=0.2,
            ),
        ),
    )

    result = detect_single_box(points, config)

    assert result.detection is not None
    detection = result.detection
    assert result.reason == "ok"
    assert detection.point_count == 16
    assert detection.center_m[0:2] == pytest.approx((0.58, -0.33), abs=0.003)
    assert detection.center_m[2] == pytest.approx(0.01)
    assert detection.pick_position_m == pytest.approx((0.58, -0.33, 0.01), abs=0.003)
    assert detection.dimensions_m == pytest.approx((0.06, 0.04, 0.02), abs=0.001)
    assert _axis_delta(detection.long_axis_yaw_rad, yaw) < math.radians(4.0)


def test_detect_single_box_rejects_sparse_partial_observation_without_partial_visibility():
    points = _partial_top_box_points(
        center_xy=(0.58, -0.33),
        observed_length_m=0.028,
        observed_width_m=0.011,
        z_m=0.0155,
        yaw_rad=0.0,
        x_count=8,
        y_count=2,
    )
    config = _detector_config(
        min_cluster_points=30,
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
        ),
    )

    result = detect_single_box(points, config)

    assert result.detection is None
    assert result.reason == "no cluster reached min_cluster_points"


def test_detect_single_box_reports_cluster_size_rejection_before_expected_box():
    points = _partial_top_box_points(
        center_xy=(0.52, 0.08),
        observed_length_m=0.056,
        observed_width_m=0.024,
        z_m=0.0155,
        yaw_rad=0.0,
    )
    config = _detector_config(
        min_cluster_points=200,
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
        ),
    )

    result = detect_single_box(points, config)

    assert result.detection is None
    assert result.reason == "no cluster reached min_cluster_points"


def test_filter_roi_and_table_keeps_only_points_above_clearance():
    points = np.asarray(
        [
            [0.0, 0.0, 0.01],
            [0.0, 0.0, 0.03],
            [0.8, 0.0, 0.03],
            [0.0, 0.0, 1.3],
        ],
        dtype=np.float64,
    )

    filtered = filter_roi_and_table(points, _detector_config().roi, table_height_m=0.0, clearance_m=0.02)

    assert filtered.tolist() == [[0.0, 0.0, 0.03]]


def test_voxel_downsample_collapses_duplicate_voxels():
    points = np.asarray(
        [
            [0.0, 0.0, 0.05],
            [0.001, 0.001, 0.051],
            [0.02, 0.0, 0.05],
        ],
        dtype=np.float64,
    )

    downsampled = voxel_downsample(points, 0.01)

    assert len(downsampled) == 2


def test_top_down_quaternion_keeps_tool_z_pointing_down():
    qx, qy, qz, qw = yaw_to_top_down_quaternion_xyzw(math.pi / 2.0)

    assert (qx, qy, qz, qw) == pytest.approx((math.sqrt(0.5), math.sqrt(0.5), 0.0, 0.0), abs=1e-6)
