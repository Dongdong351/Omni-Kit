import math
from types import SimpleNamespace

from geometry_msgs.msg import PoseStamped

from ur5_ext_control.vision_waypoint import (
    build_vision_approach_pose,
    selected_vision_pick_pose_from_candidates,
)
from ur5_ext_control.units import quat_to_rpy, rpy_to_quat


def _pick_pose(frame_id="base_link"):
    msg = PoseStamped()
    msg.header.frame_id = frame_id
    msg.pose.position.x = 0.4
    msg.pose.position.y = -0.1
    msg.pose.position.z = 0.02
    msg.pose.orientation.x = 0.1
    msg.pose.orientation.y = 0.2
    msg.pose.orientation.z = 0.3
    msg.pose.orientation.w = 0.9
    return msg


def _set_pose_rpy(msg, roll_rad, pitch_rad, yaw_rad):
    qx, qy, qz, qw = rpy_to_quat(roll_rad, pitch_rad, yaw_rad)
    msg.pose.orientation.x = qx
    msg.pose.orientation.y = qy
    msg.pose.orientation.z = qz
    msg.pose.orientation.w = qw
    return msg


def _top_down_pick_pose(yaw_rad):
    return _set_pose_rpy(_pick_pose(), math.pi, 0.0, yaw_rad)


def _tcp_pose(yaw_rad):
    return _set_pose_rpy(_pick_pose(), math.pi, 0.0, yaw_rad).pose


def _pick_pose_array(
    *,
    publishable=True,
    state="stable",
    reason="static pose locked",
    sample_count=3,
    has_selection=True,
    selected=True,
):
    return SimpleNamespace(
        detections=[
            SimpleNamespace(
                selected=selected,
                pick_pose=_pick_pose(),
            )
        ],
        has_selection=has_selection,
        selected_label="block_3",
        selection_state="tracking" if has_selection else "unselected",
        selected_pose_publishable=publishable,
        selected_pose_state=state,
        selected_pose_reason=reason,
        selected_pose_sample_count=sample_count,
    )


def _pose_yaw_rad(pose):
    return quat_to_rpy(
        pose.orientation.x,
        pose.orientation.y,
        pose.orientation.z,
        pose.orientation.w,
    )[2]


def _normalize_angle(angle_rad):
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


def _angular_delta(left_rad, right_rad):
    return abs(_normalize_angle(left_rad - right_rad))


def test_vision_approach_applies_offset_and_preserves_quaternion():
    pose, msg = build_vision_approach_pose(
        _pick_pose(),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=10.5,
    )

    assert pose is not None
    assert msg.startswith("vision approach")
    assert pose.position.x == 0.4
    assert pose.position.y == -0.1
    assert pose.position.z == 0.07
    assert pose.orientation.x == 0.1
    assert pose.orientation.y == 0.2
    assert pose.orientation.z == 0.3
    assert pose.orientation.w == 0.9
    assert "yaw_fallback" in msg


def test_vision_approach_keeps_target_yaw_when_current_tcp_is_closer():
    target_yaw = math.radians(20.0)

    pose, msg = build_vision_approach_pose(
        _top_down_pick_pose(target_yaw),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=10.5,
        current_tcp_pose_base=_tcp_pose(math.radians(25.0)),
    )

    assert pose is not None
    assert _angular_delta(_pose_yaw_rad(pose), target_yaw) < math.radians(0.001)
    assert "yaw_candidate=target" in msg


def test_vision_approach_uses_180_degree_symmetric_yaw_when_closer():
    target_yaw = math.radians(20.0)
    symmetric_yaw = target_yaw + math.pi

    pose, msg = build_vision_approach_pose(
        _top_down_pick_pose(target_yaw),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=10.5,
        current_tcp_pose_base=_tcp_pose(math.radians(-155.0)),
    )

    assert pose is not None
    assert _angular_delta(_pose_yaw_rad(pose), symmetric_yaw) < math.radians(0.001)
    assert _angular_delta(_pose_yaw_rad(pose), target_yaw) > math.radians(179.0)
    assert "yaw_candidate=target+pi" in msg


def test_build_vision_approach_pose_rejects_missing_pose():
    pose, msg = build_vision_approach_pose(
        None,
        None,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=10.0,
    )

    assert pose is None
    assert "no /vision/pick_pose" in msg


def test_build_vision_approach_pose_rejects_stale_pose():
    pose, msg = build_vision_approach_pose(
        _pick_pose(),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=12.0,
    )

    assert pose is None
    assert "stale" in msg


def test_build_vision_approach_pose_rejects_frame_mismatch():
    pose, msg = build_vision_approach_pose(
        _pick_pose("camera_color_optical_frame"),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=50.0,
        max_age_sec=1.5,
        now_monotonic=10.5,
    )

    assert pose is None
    assert "frame mismatch" in msg


def test_build_vision_approach_pose_accepts_leading_slash_frame():
    pose, _ = build_vision_approach_pose(
        _pick_pose("/base_link"),
        10.0,
        base_frame="base_link",
        approach_offset_z_mm=30.0,
        max_age_sec=1.5,
        now_monotonic=10.5,
    )

    assert pose is not None
    assert pose.position.z == 0.05


def test_selected_vision_pick_pose_prefers_publishable_pick_poses_candidate():
    selected, received_at, msg, authoritative = selected_vision_pick_pose_from_candidates(
        _pick_pose_array(),
        10.0,
        max_age_sec=5.0,
        now_monotonic=12.0,
    )

    assert selected is not None
    assert received_at == 10.0
    assert "block_3" in msg
    assert authoritative is True


def test_selected_vision_pick_pose_rejects_non_publishable_candidate_state():
    selected, received_at, msg, authoritative = selected_vision_pick_pose_from_candidates(
        _pick_pose_array(
            publishable=False,
            state="settling",
            reason="waiting for static pose settle",
            sample_count=2,
        ),
        10.0,
        max_age_sec=5.0,
        now_monotonic=12.0,
    )

    assert selected is None
    assert received_at is None
    assert "not publishable" in msg
    assert "settling" in msg
    assert authoritative is True


def test_selected_vision_pick_pose_allows_legacy_candidate_fallback_when_status_missing():
    legacy_msg = SimpleNamespace(
        detections=[SimpleNamespace(selected=True, pick_pose=_pick_pose())],
        has_selection=True,
        selected_label="block_3",
        selection_state="tracking",
    )

    selected, received_at, msg, authoritative = selected_vision_pick_pose_from_candidates(
        legacy_msg,
        10.0,
        max_age_sec=5.0,
        now_monotonic=12.0,
    )

    assert selected is None
    assert received_at is None
    assert "status unavailable" in msg
    assert authoritative is False
