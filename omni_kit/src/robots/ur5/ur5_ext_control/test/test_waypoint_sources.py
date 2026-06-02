"""SaveWaypoint source helper tests."""

from types import SimpleNamespace

import pytest
from geometry_msgs.msg import PoseStamped, Vector3

from ur5_ext_control.waypoint_sources import (
    parse_save_waypoint_source,
    pose_stamped_from_vision_detection_center,
)
from ur5_ext_control.waypoint_storage import WaypointData


def _pick_pose(x=9.0, y=9.0, z=9.0):
    pose = PoseStamped()
    pose.header.frame_id = "base_link"
    pose.pose.position.x = x
    pose.pose.position.y = y
    pose.pose.position.z = z
    pose.pose.orientation.x = 0.1
    pose.pose.orientation.y = 0.2
    pose.pose.orientation.z = 0.3
    pose.pose.orientation.w = 0.9
    return pose


def _pick_poses_msg(*detections):
    header = PoseStamped().header
    header.frame_id = "base_link"
    return SimpleNamespace(header=header, detections=list(detections))


def _detection(label, center):
    return SimpleNamespace(
        label=label,
        center_m=Vector3(x=center[0], y=center[1], z=center[2]),
        pick_pose=_pick_pose(),
    )


def test_parse_save_waypoint_source_accepts_supported_values():
    assert parse_save_waypoint_source("").kind == "tcp"
    assert parse_save_waypoint_source("tcp").kind == "tcp"
    assert parse_save_waypoint_source("vision:block_1").kind == "vision"
    assert parse_save_waypoint_source("vision:block_1").value == "block_1"
    assert parse_save_waypoint_source("waypoint:X").kind == "waypoint"
    assert parse_save_waypoint_source("waypoint:X").value == "X"


def test_parse_save_waypoint_source_rejects_missing_payload():
    with pytest.raises(ValueError):
        parse_save_waypoint_source("vision:")
    with pytest.raises(ValueError):
        parse_save_waypoint_source("waypoint:")
    with pytest.raises(ValueError):
        parse_save_waypoint_source("camera:block_1")


def test_vision_source_uses_center_position_and_pick_orientation():
    msg = _pick_poses_msg(
        _detection("block_1", (0.41, -0.12, 0.033)),
        _detection("block_2", (0.20, 0.10, 0.050)),
    )

    pose, status = pose_stamped_from_vision_detection_center(
        msg,
        "block_1",
        received_at=10.0,
        max_age_sec=5.0,
        now_monotonic=11.0,
    )

    assert pose is not None
    assert "block_1" in status
    assert pose.header.frame_id == "base_link"
    assert pose.pose.position.x == pytest.approx(0.41)
    assert pose.pose.position.y == pytest.approx(-0.12)
    assert pose.pose.position.z == pytest.approx(0.033)
    assert pose.pose.orientation.x == pytest.approx(0.1)
    assert pose.pose.orientation.w == pytest.approx(0.9)

    data = WaypointData.from_pose(
        "O",
        pose.pose,
        reference_frame="base_link",
        saved_joints_rad=[],
    )
    assert data.position_mm == pytest.approx([410.0, -120.0, 33.0])
    assert data.saved_joints_deg == []


def test_vision_source_rejects_missing_label():
    msg = _pick_poses_msg(_detection("block_1", (0.41, -0.12, 0.033)))

    pose, status = pose_stamped_from_vision_detection_center(
        msg,
        "block_9",
        received_at=10.0,
        max_age_sec=5.0,
        now_monotonic=11.0,
    )

    assert pose is None
    assert "label not found" in status
    assert "block_1" in status


def test_vision_source_rejects_stale_pick_poses():
    msg = _pick_poses_msg(_detection("block_1", (0.41, -0.12, 0.033)))

    pose, status = pose_stamped_from_vision_detection_center(
        msg,
        "block_1",
        received_at=10.0,
        max_age_sec=1.5,
        now_monotonic=12.0,
    )

    assert pose is None
    assert "stale" in status
