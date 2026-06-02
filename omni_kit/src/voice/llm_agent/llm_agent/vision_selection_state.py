"""Format current RGB-D block selection state for LLM prompt injection."""

from __future__ import annotations

import math
from typing import Any


def _string(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text if text else default


def _float_attr(obj: Any, name: str) -> float | None:
    try:
        return float(getattr(obj, name, None))
    except (TypeError, ValueError):
        return None


def _selected_detection(detections: tuple[Any, ...], selected_label: str) -> Any | None:
    for detection in detections:
        if bool(getattr(detection, "selected", False)):
            return detection
    for detection in detections:
        if _string(getattr(detection, "label", "")) == selected_label:
            return detection
    return None


def _pose_position(detection: Any) -> tuple[float, float, float] | None:
    pose_stamped = getattr(detection, "pick_pose", None)
    pose = getattr(pose_stamped, "pose", None)
    position = getattr(pose, "position", None)
    if position is None:
        return None
    try:
        return (
            float(position.x),
            float(position.y),
            float(position.z),
        )
    except (TypeError, ValueError):
        return None


def _labels(detections: tuple[Any, ...], limit: int = 8) -> str:
    labels = [
        _string(getattr(detection, "label", ""))
        for detection in detections[:limit]
        if _string(getattr(detection, "label", ""))
    ]
    if len(detections) > limit:
        labels.append("...")
    return "[" + ", ".join(labels) + "]" if labels else "[]"


def format_vision_selection_state(
    msg: Any | None,
    *,
    age_sec: float | None = None,
) -> str:
    """Return a compact CURRENT STATE line from VisionPickPoseArray-like data."""
    if msg is None:
        return "unknown (no /vision/pick_poses received yet)"

    detections = tuple(getattr(msg, "detections", ()) or ())
    selected_label = _string(getattr(msg, "selected_label", ""))
    selection_state = _string(getattr(msg, "selection_state", ""), "unknown")
    reason = _string(getattr(msg, "reason", ""), "unknown")
    try:
        candidate_count = int(getattr(msg, "candidate_count", 0))
    except (TypeError, ValueError):
        candidate_count = 0
    if candidate_count <= 0:
        candidate_count = len(detections)

    has_selection = bool(getattr(msg, "has_selection", False))
    if not has_selection or not selected_label:
        return (
            f"none (state={selection_state}, candidates={candidate_count}, "
            f"labels={_labels(detections)}, reason={reason})"
        )

    parts = [
        f"selected {selected_label}",
        f"state={selection_state}",
        f"candidates={candidate_count}",
    ]
    if age_sec is not None:
        parts.append(f"age={max(0.0, age_sec):.1f}s")

    selected = _selected_detection(detections, selected_label)
    if selected is not None:
        position = _pose_position(selected)
        if position is not None:
            parts.append(
                f"pose_m=({position[0]:.3f},{position[1]:.3f},{position[2]:.3f})"
            )
        yaw_rad = _float_attr(selected, "long_axis_yaw_rad")
        if yaw_rad is not None:
            parts.append(f"yaw_deg={math.degrees(yaw_rad):.1f}")
        confidence = _float_attr(selected, "confidence")
        if confidence is not None:
            parts.append(f"confidence={confidence:.2f}")
    else:
        parts.append("selected_detection=not_in_latest_candidates")

    return "(" + ", ".join(parts) + ")"
