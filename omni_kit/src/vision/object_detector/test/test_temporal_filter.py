from __future__ import annotations

import math

import pytest

from object_detector.box_detector import BoxDetection, yaw_to_marker_quaternion_xyzw, yaw_to_top_down_quaternion_xyzw
from object_detector.temporal_filter import TemporalBoxFilter, average_detections
from object_detector.vision_config import (
    StaticPoseConfig,
    StaticPoseRefinementConfig,
    TemporalFilterConfig,
    YawSmoothingConfig,
)


def _detection(x_m: float, y_m: float = 0.0, *, yaw_rad: float = 0.0) -> BoxDetection:
    pick_yaw = yaw_rad + math.pi / 2.0
    return BoxDetection(
        center_m=(x_m, y_m, 0.01),
        pick_position_m=(x_m, y_m, 0.01),
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=yaw_rad,
        confidence=0.8,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(yaw_rad),
    )


def _filter_config(**overrides) -> TemporalFilterConfig:
    values = {
        "enabled": True,
        "window_sec": 2.0,
        "min_detections": 3,
        "max_position_jump_m": 0.03,
        "hold_last_sec": 1.0,
    }
    values.update(overrides)
    return TemporalFilterConfig(**values)


def _static_pose_config(**overrides) -> StaticPoseConfig:
    values = {
        "enabled": True,
        "settle_window_sec": 0.5,
        "settle_min_detections": 3,
        "settle_position_tolerance_m": 0.010,
        "settle_yaw_tolerance_rad": math.radians(10.0),
        "position_tolerance_m": 0.015,
        "yaw_tolerance_rad": math.radians(10.0),
        "refinement": StaticPoseRefinementConfig(
            enabled=True,
            position_tolerance_m=0.003,
            yaw_tolerance_rad=math.radians(2.0),
            ema_alpha=0.1,
        ),
    }
    values.update(overrides)
    return StaticPoseConfig(**values)


def test_average_detections_smooths_center_and_keeps_box_geometry():
    averaged = average_detections([_detection(0.10), _detection(0.12), _detection(0.11)])

    assert averaged.center_m == pytest.approx((0.11, 0.0, 0.01))
    assert averaged.pick_position_m == pytest.approx((0.11, 0.0, 0.01))
    assert averaged.dimensions_m == pytest.approx((0.06, 0.04, 0.02))
    assert averaged.confidence == pytest.approx(0.8)
    assert averaged.point_count == 100


def test_average_detections_keeps_pick_yaw_consistent_with_long_axis():
    averaged = average_detections([
        _detection(0.10, yaw_rad=math.radians(8.0)),
        _detection(0.10, yaw_rad=math.radians(12.0)),
    ])

    assert averaged.long_axis_yaw_rad == pytest.approx(math.radians(10.0), abs=math.radians(0.1))
    assert averaged.yaw_rad == pytest.approx(math.radians(100.0), abs=math.radians(0.1))


def test_temporal_box_filter_waits_for_minimum_samples_then_holds_short_miss():
    box_filter = TemporalBoxFilter(_filter_config(min_detections=3))

    assert box_filter.update(_detection(0.10), 0.0).state == "warming"
    assert box_filter.update(_detection(0.11), 0.2).detection is None
    stable = box_filter.update(_detection(0.12), 0.4)
    assert stable.state == "stable"
    assert stable.detection is not None
    assert stable.detection.center_m[0] == pytest.approx(0.11)

    held = box_filter.update(None, 0.8)
    assert held.state == "held"
    assert held.detection is not None
    assert held.detection.center_m[0] == pytest.approx(0.11)


def test_temporal_box_filter_resets_after_large_position_jump():
    box_filter = TemporalBoxFilter(_filter_config(min_detections=2, max_position_jump_m=0.03))

    assert box_filter.update(_detection(0.10), 0.0).detection is None
    assert box_filter.update(_detection(0.11), 0.2).detection is not None

    jumped = box_filter.update(_detection(0.20), 0.4)

    assert jumped.state == "warming"
    assert jumped.detection is None
    assert jumped.sample_count == 1


def test_temporal_box_filter_yaw_smoothing_holds_axis_inside_deadband():
    box_filter = TemporalBoxFilter(
        _filter_config(
            window_sec=0.1,
            min_detections=1,
            yaw_smoothing=YawSmoothingConfig(
                enabled=True,
                deadband_rad=math.radians(3.0),
                ema_alpha=0.25,
            ),
        )
    )

    first = box_filter.update(_detection(0.10, yaw_rad=math.radians(10.0)), 0.0)
    assert first.detection is not None
    assert first.detection.long_axis_yaw_rad == pytest.approx(math.radians(10.0))

    held = box_filter.update(_detection(0.10, yaw_rad=math.radians(12.0)), 0.2)

    assert held.detection is not None
    assert held.reason.endswith("deadband")
    assert held.detection.long_axis_yaw_rad == pytest.approx(math.radians(10.0))
    assert held.detection.yaw_rad == pytest.approx(math.radians(100.0))


def test_temporal_box_filter_yaw_smoothing_applies_ema_to_axis():
    box_filter = TemporalBoxFilter(
        _filter_config(
            window_sec=0.1,
            min_detections=1,
            yaw_smoothing=YawSmoothingConfig(
                enabled=True,
                deadband_rad=math.radians(3.0),
                ema_alpha=0.25,
            ),
        )
    )

    assert box_filter.update(_detection(0.10, yaw_rad=math.radians(10.0)), 0.0).detection is not None
    smoothed = box_filter.update(_detection(0.10, yaw_rad=math.radians(18.0)), 0.2)

    assert smoothed.detection is not None
    assert smoothed.reason.endswith("ema")
    assert smoothed.detection.long_axis_yaw_rad == pytest.approx(math.radians(12.0))
    assert smoothed.detection.yaw_rad == pytest.approx(math.radians(102.0))


def test_temporal_box_filter_yaw_smoothing_treats_180_degree_axis_as_nearby():
    box_filter = TemporalBoxFilter(
        _filter_config(
            window_sec=0.1,
            min_detections=1,
            yaw_smoothing=YawSmoothingConfig(
                enabled=True,
                deadband_rad=math.radians(3.0),
                ema_alpha=0.5,
            ),
        )
    )

    assert box_filter.update(_detection(0.10, yaw_rad=math.radians(89.0)), 0.0).detection is not None
    held = box_filter.update(_detection(0.10, yaw_rad=math.radians(-89.0)), 0.2)

    assert held.detection is not None
    assert held.reason.endswith("deadband")
    assert held.detection.long_axis_yaw_rad == pytest.approx(math.radians(89.0))


def test_static_pose_filter_waits_until_detection_settles_before_locking():
    box_filter = TemporalBoxFilter(_filter_config(static_pose=_static_pose_config()))

    assert box_filter.update(_detection(0.10), 0.0).state == "warming"
    settling = box_filter.update(_detection(0.13), 0.1)
    assert settling.state == "warming"

    settling = box_filter.update(_detection(0.16), 0.2)
    assert settling.state == "settling"
    assert settling.detection is None

    assert box_filter.update(_detection(0.20), 0.9).state == "warming"
    assert box_filter.update(_detection(0.202), 1.0).state == "warming"
    stable = box_filter.update(_detection(0.201), 1.1)

    assert stable.state == "stable"
    assert stable.detection is not None
    assert stable.detection.center_m[0] == pytest.approx(0.201, abs=0.001)


def test_static_pose_filter_refines_small_jitter_but_holds_larger_valid_drift():
    box_filter = TemporalBoxFilter(_filter_config(static_pose=_static_pose_config()))

    assert box_filter.update(_detection(0.200), 0.0).detection is None
    assert box_filter.update(_detection(0.201), 0.1).detection is None
    locked = box_filter.update(_detection(0.200), 0.2)
    assert locked.detection is not None
    locked_x = locked.detection.center_m[0]

    refined = box_filter.update(_detection(0.202, yaw_rad=math.radians(1.0)), 0.3)
    assert refined.detection is not None
    assert refined.reason.endswith("refinement ema")
    assert refined.detection.center_m[0] == pytest.approx(locked_x + (0.202 - locked_x) * 0.1)
    assert refined.detection.long_axis_yaw_rad == pytest.approx(math.radians(0.1), abs=math.radians(0.01))

    held_pose = box_filter.update(_detection(0.210, yaw_rad=math.radians(5.0)), 0.4)
    assert held_pose.detection is not None
    assert held_pose.reason == "static pose locked"
    assert held_pose.detection.center_m[0] == pytest.approx(refined.detection.center_m[0])
    assert held_pose.detection.long_axis_yaw_rad == pytest.approx(refined.detection.long_axis_yaw_rad)


def test_static_pose_refinement_alpha_decays_to_floor_only_on_valid_refinement():
    refinement = StaticPoseRefinementConfig(
        enabled=True,
        position_tolerance_m=0.003,
        yaw_tolerance_rad=math.radians(2.0),
        ema_alpha=0.1,
        min_ema_alpha=0.02,
        ema_alpha_decay_rate=0.5,
    )
    box_filter = TemporalBoxFilter(
        _filter_config(static_pose=_static_pose_config(refinement=refinement))
    )

    assert box_filter.update(_detection(0.200), 0.0).detection is None
    assert box_filter.update(_detection(0.201), 0.1).detection is None
    locked = box_filter.update(_detection(0.200), 0.2)
    assert locked.detection is not None
    expected_x = locked.detection.center_m[0]

    first = box_filter.update(_detection(0.202), 0.3)
    expected_x = expected_x + (0.202 - expected_x) * 0.1
    assert first.detection is not None
    assert first.detection.center_m[0] == pytest.approx(expected_x)

    held = box_filter.update(_detection(0.210, yaw_rad=math.radians(5.0)), 0.4)
    assert held.detection is not None
    assert held.reason == "static pose locked"
    assert held.detection.center_m[0] == pytest.approx(expected_x)

    second = box_filter.update(_detection(0.202), 0.5)
    expected_x = expected_x + (0.202 - expected_x) * 0.05
    assert second.detection is not None
    assert second.detection.center_m[0] == pytest.approx(expected_x)

    third = box_filter.update(_detection(0.202), 0.6)
    expected_x = expected_x + (0.202 - expected_x) * 0.025
    assert third.detection is not None
    assert third.detection.center_m[0] == pytest.approx(expected_x)

    fourth = box_filter.update(_detection(0.202), 0.7)
    expected_x = expected_x + (0.202 - expected_x) * 0.02
    assert fourth.detection is not None
    assert fourth.detection.center_m[0] == pytest.approx(expected_x)


def test_static_pose_filter_rejects_outlier_then_reacquires_original_lock():
    box_filter = TemporalBoxFilter(_filter_config(static_pose=_static_pose_config(), hold_last_sec=1.0))

    assert box_filter.update(_detection(0.200), 0.0).detection is None
    assert box_filter.update(_detection(0.201), 0.1).detection is None
    locked = box_filter.update(_detection(0.200), 0.2)
    assert locked.detection is not None

    held = box_filter.update(_detection(0.240), 0.6)
    assert held.state == "held"
    assert held.detection is not None
    assert held.detection.center_m[0] == pytest.approx(locked.detection.center_m[0])

    outlier = box_filter.update(_detection(0.240), 1.4)
    assert outlier.state == "outlier"
    assert outlier.detection is None

    reacquired = box_filter.update(_detection(0.201), 1.5)
    assert reacquired.state == "stable"
    assert reacquired.detection is not None
    assert reacquired.detection.center_m[0] == pytest.approx(locked.detection.center_m[0], abs=0.001)
