from __future__ import annotations

import math

import pytest

from object_detector.box_detector import (
    BoxDetection,
    DetectionResult,
    yaw_to_marker_quaternion_xyzw,
    yaw_to_top_down_quaternion_xyzw,
)
from object_detector.rgbd_box_metrics import DetectionMetricsCollector, _axis_yaw_stats
from object_detector.temporal_filter import TemporalFilterStatus


def _detection(x_m: float, *, yaw_rad: float) -> BoxDetection:
    pick_yaw = yaw_rad + math.pi / 2.0
    return BoxDetection(
        center_m=(x_m, 0.0, 0.01),
        pick_position_m=(x_m, 0.0, 0.01),
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=yaw_rad,
        confidence=0.8,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(yaw_rad),
    )


def _result(detection: BoxDetection | None, reason: str = "ok") -> DetectionResult:
    return DetectionResult(
        detection=detection,
        reason=reason,
        input_point_count=200,
        finite_point_count=200,
        roi_point_count=120,
        downsampled_point_count=100,
        cluster_count=2,
        candidate_count=1 if detection is not None else 0,
    )


def test_axis_yaw_stats_treats_180_degree_symmetric_axis_as_nearby():
    stats = _axis_yaw_stats([math.radians(89.0), math.radians(-89.0)])

    assert stats is not None
    assert stats.std == pytest.approx(1.0)
    assert stats.range == pytest.approx(2.0)


def test_detection_metrics_collector_reports_rates_and_rejections():
    collector = DetectionMetricsCollector()
    detection = _detection(0.10, yaw_rad=math.radians(10.0))
    collector.add_result(
        _result(detection),
        TemporalFilterStatus(
            detection=detection,
            state="stable",
            sample_count=3,
            reason="temporal average",
        ),
    )
    collector.add_result(
        _result(None, reason="no points inside ROI above table"),
        TemporalFilterStatus(
            detection=None,
            state="miss",
            sample_count=0,
            reason="no raw detection",
        ),
    )

    lines = collector.format_summary_lines(elapsed_sec=2.0)

    assert collector.raw_detection_rate == pytest.approx(0.5)
    assert collector.stable_detection_rate == pytest.approx(0.5)
    assert any("raw_detection_rate=50.0%" in line for line in lines)
    assert any("stable_detection_rate=50.0%" in line for line in lines)
    assert any("no points inside ROI above table=1" in line for line in lines)
    assert any("temporal_states=miss=1, stable=1" in line for line in lines)
