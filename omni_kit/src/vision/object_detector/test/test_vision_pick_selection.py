from __future__ import annotations

import math

from object_detector.box_detector import BoxDetection, yaw_to_marker_quaternion_xyzw, yaw_to_top_down_quaternion_xyzw
from object_detector.vision_pick_selection import (
    LabeledDetection,
    StableLabelTracker,
    VisionPickSelectionTracker,
    selected_detection_by_label,
)


def _detection(center):
    yaw = 0.0
    return BoxDetection(
        center_m=center,
        pick_position_m=center,
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=math.pi / 2.0,
        long_axis_yaw_rad=yaw,
        confidence=0.9,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(math.pi / 2.0),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(yaw),
    )


def test_stable_label_tracker_uses_one_based_block_labels():
    tracker = StableLabelTracker(max_tracking_distance_m=0.06)
    labeled = tracker.label_detections(
        [_detection((0.0, 0.0, 0.01)), _detection((0.1, 0.0, 0.01))],
        max_count=10,
    )

    assert [item.label for item in labeled] == ["block_1", "block_2"]
    assert [item.rank for item in labeled] == [1, 2]


def test_stable_label_tracker_keeps_labels_when_candidate_order_changes():
    tracker = StableLabelTracker(max_tracking_distance_m=0.06)
    first = tracker.label_detections(
        [_detection((0.0, 0.0, 0.01)), _detection((0.2, 0.0, 0.01))],
        max_count=10,
    )
    second = tracker.label_detections(
        [_detection((0.205, 0.0, 0.01)), _detection((0.0, 0.0, 0.01))],
        max_count=10,
    )

    assert [item.label for item in first] == ["block_1", "block_2"]
    assert [item.label for item in second] == ["block_2", "block_1"]
    assert [item.rank for item in second] == [2, 1]


def test_stable_label_tracker_does_not_reuse_missing_block_number_for_new_location():
    tracker = StableLabelTracker(max_tracking_distance_m=0.06)
    first = tracker.label_detections([_detection((0.0, 0.0, 0.01))], max_count=10)
    missing = tracker.label_detections([], max_count=10)
    second = tracker.label_detections([_detection((0.2, 0.0, 0.01))], max_count=10)

    assert [item.label for item in first] == ["block_1"]
    assert missing == ()
    assert [item.label for item in second] == ["block_2"]


def test_stable_label_tracker_reconnects_missing_block_near_previous_center():
    tracker = StableLabelTracker(max_tracking_distance_m=0.06)
    first = tracker.label_detections([_detection((0.0, 0.0, 0.01))], max_count=10)
    missing = tracker.label_detections([], max_count=10)
    second = tracker.label_detections([_detection((0.03, 0.0, 0.01))], max_count=10)

    assert [item.label for item in first] == ["block_1"]
    assert missing == ()
    assert [item.label for item in second] == ["block_1"]


def test_selection_tracker_keeps_selected_label_when_candidate_order_changes():
    label_tracker = StableLabelTracker(max_tracking_distance_m=0.06)
    first = label_tracker.label_detections(
        [_detection((0.0, 0.0, 0.01)), _detection((0.2, 0.0, 0.01))],
        max_count=10,
    )
    tracker = VisionPickSelectionTracker()
    assert tracker.select("block_2", first, 1.0) is not None

    second = label_tracker.label_detections(
        [_detection((0.205, 0.0, 0.01)), _detection((0.0, 0.0, 0.01))],
        max_count=10,
    )
    selected = tracker.update(
        second,
        1.1,
        max_tracking_distance_m=0.06,
        lost_timeout_sec=1.0,
    )

    assert selected is not None
    assert selected.label == "block_2"
    assert tracker.selected_label == "block_2"
    assert tracker.state == "tracking"


def test_selection_tracker_marks_lost_when_selected_label_is_absent():
    labeled = (
        StableLabelTracker(max_tracking_distance_m=0.06)
        .label_detections([_detection((0.0, 0.0, 0.01))], max_count=10)
    )
    tracker = VisionPickSelectionTracker()
    assert tracker.select("block_1", labeled, 1.0) is not None

    absent_selected = (
        LabeledDetection(label="block_2", rank=2, detection=_detection((0.0, 0.0, 0.01))),
    )

    assert tracker.update(
        absent_selected,
        1.1,
        max_tracking_distance_m=0.06,
        lost_timeout_sec=1.0,
    ) is None
    assert tracker.selected_label == "block_1"
    assert tracker.state == "lost"


def test_selection_tracker_clears_after_lost_timeout():
    labeled = (
        StableLabelTracker(max_tracking_distance_m=0.06)
        .label_detections([_detection((0.0, 0.0, 0.01))], max_count=10)
    )
    tracker = VisionPickSelectionTracker()
    assert tracker.select("block_1", labeled, 1.0) is not None

    assert tracker.update((), 1.5, max_tracking_distance_m=0.06, lost_timeout_sec=1.0) is None
    assert tracker.has_selection
    assert tracker.state == "lost"

    assert tracker.update((), 2.2, max_tracking_distance_m=0.06, lost_timeout_sec=1.0) is None
    assert not tracker.has_selection
    assert tracker.state == "unselected"


def test_selected_detection_by_label_returns_none_for_unknown_label():
    labeled = (
        StableLabelTracker(max_tracking_distance_m=0.06)
        .label_detections([_detection((0.0, 0.0, 0.01))], max_count=10)
    )

    assert selected_detection_by_label(labeled, "block_9") is None
