from __future__ import annotations

import math

from object_detector.box_detector import (
    BoxDetection,
    yaw_to_marker_quaternion_xyzw,
    yaw_to_top_down_quaternion_xyzw,
)
from object_detector.rgbd_box_detector import (
    pnp_correction_enabled_parameter_override,
    selected_detection_for_pick_pose_publish,
)
from object_detector.temporal_filter import TemporalFilterStatus
from object_detector.vision_pick_selection import LabeledDetection


class _FakeParameter:
    def __init__(self, value):
        self.value = value


class _FakeNode:
    def __init__(self, value):
        self._value = value
        self.declared_names = []

    def declare_parameter(self, name, *_args, **_kwargs):
        self.declared_names.append(name)
        return _FakeParameter(self._value)


def _detection(x_m: float) -> BoxDetection:
    yaw = 0.0
    pick_yaw = math.pi / 2.0
    return BoxDetection(
        center_m=(x_m, 0.0, 0.01),
        pick_position_m=(x_m, 0.0, 0.01),
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=yaw,
        confidence=0.9,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(yaw),
    )


def test_pnp_correction_enabled_parameter_override_accepts_bool_and_auto():
    assert pnp_correction_enabled_parameter_override(_FakeNode(False)) is False
    assert pnp_correction_enabled_parameter_override(_FakeNode(True)) is True
    assert pnp_correction_enabled_parameter_override(_FakeNode("auto")) is None
    assert pnp_correction_enabled_parameter_override(_FakeNode(None)) is None


def test_selected_pick_pose_publish_uses_selected_detection_while_temporal_filter_warms():
    selected_detection = _detection(0.10)
    selected = LabeledDetection(label="block_1", rank=1, detection=selected_detection)

    decision = selected_detection_for_pick_pose_publish(
        selected,
        TemporalFilterStatus(
            detection=None,
            state="warming",
            sample_count=1,
            reason="waiting for temporal samples",
            allow_raw_fallback=True,
        ),
    )

    assert decision.detection is selected_detection
    assert decision.state == "warming"
    assert decision.reason == "waiting for temporal samples"
    assert decision.sample_count == 1
    assert decision.publishable is True


def test_selected_pick_pose_publish_waits_while_static_pose_settles():
    selected_detection = _detection(0.10)
    selected = LabeledDetection(label="block_1", rank=1, detection=selected_detection)

    decision = selected_detection_for_pick_pose_publish(
        selected,
        TemporalFilterStatus(
            detection=None,
            state="settling",
            sample_count=2,
            reason="waiting for static pose settle",
        ),
    )

    assert decision.detection is None
    assert decision.state == "settling"
    assert decision.reason == "waiting for static pose settle"
    assert decision.sample_count == 2
    assert decision.publishable is False


def test_selected_pick_pose_publish_uses_temporal_detection_when_filter_is_stable():
    selected_detection = _detection(0.10)
    selected = LabeledDetection(label="block_1", rank=1, detection=selected_detection)
    stable_detection = _detection(0.12)

    decision = selected_detection_for_pick_pose_publish(
        selected,
        TemporalFilterStatus(
            detection=stable_detection,
            state="stable",
            sample_count=3,
            reason="temporal average",
        ),
    )

    assert decision.detection is stable_detection
    assert decision.state == "stable"
    assert decision.reason == "temporal average"
    assert decision.sample_count == 3
    assert decision.publishable is True
