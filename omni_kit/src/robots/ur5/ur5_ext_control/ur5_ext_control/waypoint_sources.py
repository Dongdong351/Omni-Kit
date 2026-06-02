"""Helpers for resolving SaveWaypoint source values.

SaveWaypoint keeps `source` optional at the service-contract level:
empty/`tcp` captures the current TCP, `vision:<label>` captures a labeled
VisionPickPose center, and `waypoint:<name>` copies an existing waypoint.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Optional

from geometry_msgs.msg import PoseStamped


@dataclass(frozen=True)
class SaveWaypointSource:
    kind: str
    value: str = ""


def parse_save_waypoint_source(source: str) -> SaveWaypointSource:
    """Parse SaveWaypoint.source into a normalized source descriptor."""
    raw = str(source or "").strip()
    if not raw or raw.lower() == "tcp":
        return SaveWaypointSource(kind="tcp")
    if raw.startswith("vision:"):
        label = raw.split(":", 1)[1].strip()
        if not label:
            raise ValueError("vision source requires a label, e.g. vision:block_1")
        return SaveWaypointSource(kind="vision", value=label)
    if raw.startswith("waypoint:"):
        name = raw.split(":", 1)[1].strip()
        if not name:
            raise ValueError("waypoint source requires a name, e.g. waypoint:X")
        return SaveWaypointSource(kind="waypoint", value=name)
    raise ValueError(
        "unsupported source "
        f"{raw!r}; expected empty, 'tcp', 'vision:<label>', or 'waypoint:<name>'"
    )


def pose_stamped_from_vision_detection_center(
    pick_poses_msg: Any,
    label: str,
    *,
    received_at: Optional[float],
    max_age_sec: float,
    now_monotonic: Optional[float] = None,
) -> "tuple[Optional[PoseStamped], str]":
    """Return a PoseStamped using detection.center_m and pick_pose orientation.

    The returned pose keeps the frame from VisionPickPoseArray.header.frame_id
    when available. The caller can then transform it into its base frame.
    """
    if pick_poses_msg is None or received_at is None:
        return None, "no /vision/pick_poses received"
    now = time.monotonic() if now_monotonic is None else float(now_monotonic)
    age_sec = now - float(received_at)
    if max_age_sec > 0.0 and age_sec > float(max_age_sec):
        return None, f"stale /vision/pick_poses age={age_sec:.2f}s max={float(max_age_sec):.2f}s"

    wanted = str(label or "").strip()
    detections = list(getattr(pick_poses_msg, "detections", []) or [])
    detection = None
    for candidate in detections:
        if str(getattr(candidate, "label", "")).strip() == wanted:
            detection = candidate
            break
    if detection is None:
        available = [
            str(getattr(candidate, "label", "")).strip()
            for candidate in detections
            if str(getattr(candidate, "label", "")).strip()
        ]
        return None, f"vision label not found: {wanted!r}; available={available}"

    pick_pose = getattr(detection, "pick_pose", None)
    center = getattr(detection, "center_m", None)
    if pick_pose is None or center is None:
        return None, f"vision detection {wanted!r} missing pick_pose or center_m"

    msg = PoseStamped()
    array_header = getattr(pick_poses_msg, "header", None)
    msg.header.stamp = getattr(array_header, "stamp", msg.header.stamp)
    msg.header.frame_id = str(
        getattr(array_header, "frame_id", "")
        or getattr(getattr(pick_pose, "header", None), "frame_id", "")
    )
    msg.pose.position.x = float(center.x)
    msg.pose.position.y = float(center.y)
    msg.pose.position.z = float(center.z)
    orientation = pick_pose.pose.orientation
    msg.pose.orientation.x = float(orientation.x)
    msg.pose.orientation.y = float(orientation.y)
    msg.pose.orientation.z = float(orientation.z)
    msg.pose.orientation.w = float(orientation.w)
    return msg, f"vision center source={wanted!r} age={age_sec:.2f}s"
