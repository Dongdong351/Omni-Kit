from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from object_detector.box_detector import (
    BoxDetection,
    detection_with_axis_yaw,
    yaw_to_marker_quaternion_xyzw,
    yaw_to_top_down_quaternion_xyzw,
)
from object_detector.vision_config import TemporalFilterConfig


@dataclass(frozen=True)
class TemporalFilterStatus:
    detection: BoxDetection | None
    state: str
    sample_count: int
    reason: str
    allow_raw_fallback: bool = False


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _circular_mean(angles_rad: list[float]) -> float:
    if not angles_rad:
        return 0.0
    sin_sum = sum(math.sin(angle) for angle in angles_rad)
    cos_sum = sum(math.cos(angle) for angle in angles_rad)
    return _normalize_angle(math.atan2(sin_sum, cos_sum))


def _axis_angle_mean(angles_rad: list[float]) -> float:
    if not angles_rad:
        return 0.0
    sin_sum = sum(math.sin(angle * 2.0) for angle in angles_rad)
    cos_sum = sum(math.cos(angle * 2.0) for angle in angles_rad)
    return _normalize_angle(0.5 * math.atan2(sin_sum, cos_sum))


def _axis_angle_delta_rad(target_rad: float, reference_rad: float) -> float:
    return 0.5 * _normalize_angle(2.0 * (target_rad - reference_rad))


def _pick_yaw_offset_rad(detection: BoxDetection) -> float:
    return _normalize_angle(detection.yaw_rad - detection.long_axis_yaw_rad - math.pi / 2.0)


def _with_axis_yaw(detection: BoxDetection, long_axis_yaw_rad: float) -> BoxDetection:
    return detection_with_axis_yaw(detection, long_axis_yaw_rad)


def _with_pose(
    detection: BoxDetection,
    *,
    center_m: tuple[float, float, float],
    pick_position_m: tuple[float, float, float],
    long_axis_yaw_rad: float,
) -> BoxDetection:
    pick_yaw_offset = _pick_yaw_offset_rad(detection)
    yaw = _normalize_angle(long_axis_yaw_rad + math.pi / 2.0 + pick_yaw_offset)
    return BoxDetection(
        center_m=center_m,
        pick_position_m=pick_position_m,
        dimensions_m=detection.dimensions_m,
        yaw_rad=yaw,
        long_axis_yaw_rad=long_axis_yaw_rad,
        confidence=detection.confidence,
        point_count=detection.point_count,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(long_axis_yaw_rad),
        yaw_source=detection.yaw_source,
        image_yaw_rad=detection.image_yaw_rad,
        yaw_confidence=detection.yaw_confidence,
        image_overlap=detection.image_overlap,
        image_contour_area_px=detection.image_contour_area_px,
        support_snapped=detection.support_snapped,
        support_height_m=detection.support_height_m,
    )


def _mean_optional(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return float(np.mean(present))


def average_detections(detections: list[BoxDetection]) -> BoxDetection:
    if not detections:
        raise ValueError("detections must not be empty.")
    centers = np.asarray([detection.center_m for detection in detections], dtype=np.float64)
    pick_positions = np.asarray([detection.pick_position_m for detection in detections], dtype=np.float64)
    dimensions = np.asarray([detection.dimensions_m for detection in detections], dtype=np.float64)
    center = tuple(float(value) for value in np.mean(centers, axis=0))
    pick_position = tuple(float(value) for value in np.mean(pick_positions, axis=0))
    dims = tuple(float(value) for value in np.mean(dimensions, axis=0))
    long_yaw = _axis_angle_mean([detection.long_axis_yaw_rad for detection in detections])
    pick_yaw_offset = _circular_mean([_pick_yaw_offset_rad(detection) for detection in detections])
    yaw = _normalize_angle(long_yaw + math.pi / 2.0 + pick_yaw_offset)
    support_heights = [detection.support_height_m for detection in detections]
    support_snapped = all(detection.support_snapped for detection in detections) and (
        max(support_heights) - min(support_heights) <= 1e-6
    )
    support_height = float(np.mean(support_heights)) if support_snapped else 0.0
    return BoxDetection(
        center_m=center,
        pick_position_m=pick_position,
        dimensions_m=dims,
        yaw_rad=yaw,
        long_axis_yaw_rad=long_yaw,
        confidence=float(np.mean([detection.confidence for detection in detections])),
        point_count=int(round(float(np.mean([detection.point_count for detection in detections])))),
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(long_yaw),
        yaw_source="temporal",
        image_yaw_rad=_mean_optional([detection.image_yaw_rad for detection in detections]),
        yaw_confidence=_mean_optional([detection.yaw_confidence for detection in detections]),
        image_overlap=_mean_optional([detection.image_overlap for detection in detections]),
        image_contour_area_px=_mean_optional([detection.image_contour_area_px for detection in detections]),
        support_snapped=support_snapped,
        support_height_m=support_height,
    )


def _center_distance_m(left: BoxDetection, right: BoxDetection) -> float:
    return math.sqrt(
        (left.center_m[0] - right.center_m[0]) ** 2
        + (left.center_m[1] - right.center_m[1]) ** 2
        + (left.center_m[2] - right.center_m[2]) ** 2
    )


def _max_center_spread_m(detections: list[BoxDetection]) -> float:
    max_spread = 0.0
    for left_index, left in enumerate(detections):
        for right in detections[left_index + 1:]:
            max_spread = max(max_spread, _center_distance_m(left, right))
    return max_spread


def _max_axis_spread_rad(detections: list[BoxDetection]) -> float:
    max_spread = 0.0
    for left_index, left in enumerate(detections):
        for right in detections[left_index + 1:]:
            max_spread = max(
                max_spread,
                abs(_axis_angle_delta_rad(left.long_axis_yaw_rad, right.long_axis_yaw_rad)),
            )
    return max_spread


def _blend_tuple(
    base: tuple[float, float, float],
    target: tuple[float, float, float],
    alpha: float,
) -> tuple[float, float, float]:
    return tuple(float(base[index] + (target[index] - base[index]) * alpha) for index in range(3))


class TemporalBoxFilter:
    def __init__(self, config: TemporalFilterConfig):
        self._config = config
        self._history: deque[tuple[float, BoxDetection]] = deque()
        self._last_stable: BoxDetection | None = None
        self._last_stable_time_sec = 0.0
        self._static_refinement_count = 0

    def update(self, detection: BoxDetection | None, now_sec: float) -> TemporalFilterStatus:
        if not self._config.enabled:
            return TemporalFilterStatus(
                detection=detection,
                state="raw",
                sample_count=1 if detection is not None else 0,
                reason="temporal filter disabled",
            )

        if self._static_pose_enabled:
            return self._update_static_pose(detection, now_sec)

        if detection is None:
            self._prune(now_sec)
            if self._last_stable is not None and now_sec - self._last_stable_time_sec <= self._config.hold_last_sec:
                return TemporalFilterStatus(
                    detection=self._last_stable,
                    state="held",
                    sample_count=len(self._history),
                    reason="holding last stable detection during short miss",
                )
            return TemporalFilterStatus(
                detection=None,
                state="miss",
                sample_count=len(self._history),
                reason="no raw detection",
            )

        if self._last_stable is not None and _center_distance_m(detection, self._last_stable) > self._config.max_position_jump_m:
            self._history.clear()
            self._last_stable = None
            self._last_stable_time_sec = 0.0

        self._history.append((now_sec, detection))
        self._prune(now_sec)

        if len(self._history) < self._config.min_detections:
            return TemporalFilterStatus(
                detection=None,
                state="warming",
                sample_count=len(self._history),
                reason=f"waiting for {self._config.min_detections} stable detections",
                allow_raw_fallback=True,
            )

        stable = average_detections([item[1] for item in self._history])
        stable, smoothing_reason = self._smooth_yaw(stable)
        self._last_stable = stable
        self._last_stable_time_sec = now_sec
        return TemporalFilterStatus(
            detection=stable,
            state="stable",
            sample_count=len(self._history),
            reason=smoothing_reason,
        )

    @property
    def _static_pose_enabled(self) -> bool:
        config = self._config.static_pose
        return config is not None and config.enabled

    def _prune(self, now_sec: float) -> None:
        cutoff_sec = now_sec - self._config.window_sec
        while self._history and self._history[0][0] < cutoff_sec:
            self._history.popleft()

    def _prune_static(self, now_sec: float) -> None:
        static_config = self._config.static_pose
        if static_config is None:
            return
        cutoff_sec = now_sec - static_config.settle_window_sec
        while self._history and self._history[0][0] < cutoff_sec:
            self._history.popleft()

    def _update_static_pose(self, detection: BoxDetection | None, now_sec: float) -> TemporalFilterStatus:
        if detection is None:
            self._prune_static(now_sec)
            return self._static_miss_status(now_sec, reason="no raw detection", state="miss")

        if self._last_stable is None:
            return self._update_static_before_lock(detection, now_sec)
        return self._update_static_after_lock(detection, now_sec)

    def _update_static_before_lock(self, detection: BoxDetection, now_sec: float) -> TemporalFilterStatus:
        static_config = self._config.static_pose
        if static_config is None:
            raise RuntimeError("static pose config is not set.")

        self._history.append((now_sec, detection))
        self._prune_static(now_sec)
        samples = [item[1] for item in self._history]
        if len(samples) < static_config.settle_min_detections:
            return TemporalFilterStatus(
                detection=None,
                state="warming",
                sample_count=len(samples),
                reason=f"waiting for {static_config.settle_min_detections} static pose detections",
            )

        center_spread = _max_center_spread_m(samples)
        yaw_spread = _max_axis_spread_rad(samples)
        if (
            center_spread > static_config.settle_position_tolerance_m
            or yaw_spread > static_config.settle_yaw_tolerance_rad
        ):
            return TemporalFilterStatus(
                detection=None,
                state="settling",
                sample_count=len(samples),
                reason=(
                    "waiting for static pose settle; "
                    f"center_spread={center_spread:.4f}m yaw_spread={yaw_spread:.4f}rad"
                ),
            )

        stable = average_detections(samples)
        self._last_stable = stable
        self._last_stable_time_sec = now_sec
        self._static_refinement_count = 0
        return TemporalFilterStatus(
            detection=stable,
            state="stable",
            sample_count=len(samples),
            reason="static pose locked",
        )

    def _update_static_after_lock(self, detection: BoxDetection, now_sec: float) -> TemporalFilterStatus:
        static_config = self._config.static_pose
        if static_config is None or self._last_stable is None:
            raise RuntimeError("static pose lock is not set.")

        position_delta = _center_distance_m(detection, self._last_stable)
        yaw_delta = abs(_axis_angle_delta_rad(detection.long_axis_yaw_rad, self._last_stable.long_axis_yaw_rad))
        if position_delta > static_config.position_tolerance_m or yaw_delta > static_config.yaw_tolerance_rad:
            return self._static_miss_status(
                now_sec,
                reason=(
                    "raw detection outside static pose tolerance; "
                    f"position_delta={position_delta:.4f}m yaw_delta={yaw_delta:.4f}rad"
                ),
                state="outlier",
            )

        self._last_stable_time_sec = now_sec
        refined = self._refine_static_pose(detection, position_delta, yaw_delta)
        if refined is not None:
            self._last_stable = refined
            return TemporalFilterStatus(
                detection=refined,
                state="stable",
                sample_count=len(self._history),
                reason="static pose locked + refinement ema",
            )
        return TemporalFilterStatus(
            detection=self._last_stable,
            state="stable",
            sample_count=len(self._history),
            reason="static pose locked",
        )

    def _static_miss_status(self, now_sec: float, *, reason: str, state: str) -> TemporalFilterStatus:
        if self._last_stable is not None and now_sec - self._last_stable_time_sec <= self._config.hold_last_sec:
            return TemporalFilterStatus(
                detection=self._last_stable,
                state="held",
                sample_count=len(self._history),
                reason=f"holding static pose during short {state}; {reason}",
            )
        return TemporalFilterStatus(
            detection=None,
            state=state,
            sample_count=len(self._history),
            reason=reason,
        )

    def _refine_static_pose(
        self,
        detection: BoxDetection,
        position_delta: float,
        yaw_delta: float,
    ) -> BoxDetection | None:
        static_config = self._config.static_pose
        if static_config is None or self._last_stable is None:
            return None
        refinement = static_config.refinement
        if refinement is None or not refinement.enabled:
            return None
        if position_delta > refinement.position_tolerance_m or yaw_delta > refinement.yaw_tolerance_rad:
            return None

        alpha = self._static_refinement_alpha()
        long_yaw_delta = _axis_angle_delta_rad(
            detection.long_axis_yaw_rad,
            self._last_stable.long_axis_yaw_rad,
        )
        long_yaw = _normalize_angle(self._last_stable.long_axis_yaw_rad + long_yaw_delta * alpha)
        refined = _with_pose(
            self._last_stable,
            center_m=_blend_tuple(self._last_stable.center_m, detection.center_m, alpha),
            pick_position_m=_blend_tuple(
                self._last_stable.pick_position_m,
                detection.pick_position_m,
                alpha,
            ),
            long_axis_yaw_rad=long_yaw,
        )
        self._static_refinement_count += 1
        return refined

    def _static_refinement_alpha(self) -> float:
        static_config = self._config.static_pose
        if static_config is None or static_config.refinement is None:
            return 1.0
        refinement = static_config.refinement
        decayed = refinement.ema_alpha * (refinement.ema_alpha_decay_rate ** self._static_refinement_count)
        return max(refinement.min_ema_alpha, decayed)

    def _smooth_yaw(self, detection: BoxDetection) -> tuple[BoxDetection, str]:
        config = self._config.yaw_smoothing
        if config is None or not config.enabled:
            return detection, "temporal average"
        if self._last_stable is None:
            return detection, "temporal average + yaw smoothing initialized"

        delta = _axis_angle_delta_rad(detection.long_axis_yaw_rad, self._last_stable.long_axis_yaw_rad)
        if abs(delta) <= config.deadband_rad:
            long_yaw = self._last_stable.long_axis_yaw_rad
            reason = "temporal average + yaw smoothing deadband"
        else:
            long_yaw = _normalize_angle(self._last_stable.long_axis_yaw_rad + delta * config.ema_alpha)
            reason = "temporal average + yaw smoothing ema"
        return _with_axis_yaw(detection, long_yaw), reason
