"""Vision-derived virtual waypoint helpers."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Optional

from geometry_msgs.msg import Pose, PoseStamped

from .units import quat_to_rpy, rpy_to_quat


def _normalized_frame(frame_id: str) -> str:
    return str(frame_id).strip().lstrip("/")


def _normalize_angle(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _angular_distance(left_rad: float, right_rad: float) -> float:
    return abs(_normalize_angle(left_rad - right_rad))


def _pose_yaw_rad(pose: Pose) -> float:
    return quat_to_rpy(
        pose.orientation.x,
        pose.orientation.y,
        pose.orientation.z,
        pose.orientation.w,
    )[2]


def _set_pose_yaw(pose: Pose, yaw_rad: float) -> None:
    roll_rad, pitch_rad, _ = quat_to_rpy(
        pose.orientation.x,
        pose.orientation.y,
        pose.orientation.z,
        pose.orientation.w,
    )
    qx, qy, qz, qw = rpy_to_quat(roll_rad, pitch_rad, yaw_rad)
    pose.orientation.x = qx
    pose.orientation.y = qy
    pose.orientation.z = qz
    pose.orientation.w = qw


def _select_nearest_symmetric_yaw(
    target_yaw_rad: float,
    current_yaw_rad: float,
) -> tuple[float, str, float]:
    candidates = (
        (target_yaw_rad, "target"),
        (_normalize_angle(target_yaw_rad + math.pi), "target+pi"),
    )
    selected_yaw, label = min(
        candidates,
        key=lambda candidate: _angular_distance(candidate[0], current_yaw_rad),
    )
    return selected_yaw, label, _angular_distance(selected_yaw, current_yaw_rad)


def build_vision_approach_pose(
    pose_stamped: Optional[PoseStamped],
    received_at_monotonic: Optional[float],
    *,
    base_frame: str,
    approach_offset_z_mm: float,
    max_age_sec: float,
    now_monotonic: float,
    current_tcp_pose_base: Optional[Pose] = None,
    current_tcp_pose_status: str = "no current TCP pose",
    pose_topic_label: str = "/vision/pick_pose",
) -> tuple[Optional[Pose], str]:
    """Return a base-frame TCP approach pose from latest vision pick pose."""
    if pose_stamped is None or received_at_monotonic is None:
        return None, f"no {pose_topic_label} received"

    age_sec = float(now_monotonic) - float(received_at_monotonic)
    if max_age_sec > 0.0 and age_sec > max_age_sec:
        return None, (
            f"stale {pose_topic_label} age={age_sec:.2f}s "
            f"max={max_age_sec:.2f}s"
        )

    pose_frame = _normalized_frame(pose_stamped.header.frame_id)
    expected_frame = _normalized_frame(base_frame)
    if pose_frame != expected_frame:
        frame_id = pose_stamped.header.frame_id
        return None, (
            f"frame mismatch: {pose_topic_label} frame={frame_id!r} "
            f"expected={base_frame!r}"
        )

    pose = deepcopy(pose_stamped.pose)
    pose.position.z += float(approach_offset_z_mm) / 1000.0
    yaw_msg: str
    if current_tcp_pose_base is None:
        yaw_msg = f"yaw_fallback={current_tcp_pose_status}"
    else:
        target_yaw = _pose_yaw_rad(pose)
        current_yaw = _pose_yaw_rad(current_tcp_pose_base)
        selected_yaw, label, distance = _select_nearest_symmetric_yaw(
            target_yaw,
            current_yaw,
        )
        _set_pose_yaw(pose, selected_yaw)
        yaw_msg = (
            f"yaw_candidate={label} "
            f"target={math.degrees(target_yaw):.1f}deg "
            f"current={math.degrees(current_yaw):.1f}deg "
            f"delta={math.degrees(distance):.1f}deg"
        )
    return pose, (
        f"vision approach source={pose_topic_label} age={age_sec:.2f}s "
        f"offset_z={float(approach_offset_z_mm):.1f}mm "
        f"{yaw_msg}"
    )


def selected_vision_pick_pose_from_candidates(
    pick_poses_msg: Any | None,
    received_at_monotonic: Optional[float],
    *,
    max_age_sec: float,
    now_monotonic: float,
) -> tuple[Optional[PoseStamped], Optional[float], str, bool]:
    """Return publishable selected pose from /vision/pick_poses when status is authoritative."""
    if pick_poses_msg is None or received_at_monotonic is None:
        return None, None, "no /vision/pick_poses received", False

    age_sec = float(now_monotonic) - float(received_at_monotonic)
    if max_age_sec > 0.0 and age_sec > max_age_sec:
        return None, None, (
            f"stale /vision/pick_poses age={age_sec:.2f}s max={max_age_sec:.2f}s"
        ), False

    selection_state = str(getattr(pick_poses_msg, "selection_state", "")).strip().lower()
    selected_detections = [
        detection
        for detection in getattr(pick_poses_msg, "detections", ())
        if bool(getattr(detection, "selected", False))
    ]
    if (
        not bool(getattr(pick_poses_msg, "has_selection", False))
        or selection_state in {"unselected", "lost"}
        or not selected_detections
    ):
        return None, None, (
            "no selected vision block "
            f"(selection_state={getattr(pick_poses_msg, 'selection_state', '')!r})"
        ), True

    state = str(getattr(pick_poses_msg, "selected_pose_state", "")).strip()
    reason = str(getattr(pick_poses_msg, "selected_pose_reason", "")).strip()
    sample_count = int(getattr(pick_poses_msg, "selected_pose_sample_count", 0))
    has_authoritative_status = bool(state or reason or sample_count > 0)
    if not has_authoritative_status:
        return None, None, "selected /vision/pick_poses status unavailable", False

    if not bool(getattr(pick_poses_msg, "selected_pose_publishable", False)):
        return None, None, (
            "selected vision pose is not publishable "
            f"(state={state!r}, reason={reason!r}, samples={sample_count})"
        ), True

    selected_label = str(getattr(pick_poses_msg, "selected_label", "")).strip()
    return selected_detections[0].pick_pose, received_at_monotonic, (
        "selected vision pose from /vision/pick_poses "
        f"(selected_label={selected_label!r}, state={state!r}, samples={sample_count})"
    ), True
