"""SaveWaypoint vision source yaw normalization dry tests."""

import math
from types import SimpleNamespace

import pytest
from geometry_msgs.msg import Pose, PoseStamped, Vector3

from ur5_ext_control.node import ExtControlNode
from ur5_ext_control.units import quat_to_rpy, rpy_to_quat
from ur5_ext_control.waypoint_storage import WaypointStorage, YamlBackend


class _FakeLogger:
    def __init__(self):
        self.warns = []
        self.infos = []

    def warn(self, msg):
        self.warns.append(str(msg))

    def info(self, msg):
        self.infos.append(str(msg))


class _IdentityResolver:
    @staticmethod
    def transform_to_base_frame(pose_stamped):
        return pose_stamped.pose, "identity"


def _pose_stamped_with_yaw(yaw_deg):
    msg = PoseStamped()
    msg.header.frame_id = "base_link"
    msg.pose.position.x = 0.41
    msg.pose.position.y = -0.12
    msg.pose.position.z = 0.033
    qx, qy, qz, qw = rpy_to_quat(math.pi, 0.0, math.radians(yaw_deg))
    msg.pose.orientation.x = qx
    msg.pose.orientation.y = qy
    msg.pose.orientation.z = qz
    msg.pose.orientation.w = qw
    return msg


def _pose_yaw_deg(pose):
    yaw = quat_to_rpy(
        pose.orientation.x,
        pose.orientation.y,
        pose.orientation.z,
        pose.orientation.w,
    )[2]
    return math.degrees(yaw)


def _angle_delta_deg(left_deg, right_deg):
    return abs((left_deg - right_deg + 180.0) % 360.0 - 180.0)


def _pick_poses_msg(vision_yaw_deg):
    pick_pose = _pose_stamped_with_yaw(vision_yaw_deg)
    header = PoseStamped().header
    header.frame_id = "base_link"
    return SimpleNamespace(
        header=header,
        detections=[
            SimpleNamespace(
                label="block_1",
                center_m=Vector3(x=0.41, y=-0.12, z=0.033),
                pick_pose=pick_pose,
            )
        ],
    )


def _make_handler_target(tmp_path, *, vision_yaw_deg, current_tcp_yaw_deg):
    logger = _FakeLogger()
    target = SimpleNamespace()
    target._latest_vision_pick_poses = _pick_poses_msg(vision_yaw_deg)
    target._latest_vision_pick_poses_at = 10.0
    target._vision_pose_max_age_sec = 0.0
    target._vision_pick_poses_topic = "/vision/pick_poses"
    target._base_frame = "base_link"
    target._tcp_offset_xyz_mm = [0.0, 0.0, 0.0]
    target._resolver = _IdentityResolver()
    target._waypoint_storage = WaypointStorage(YamlBackend(str(tmp_path)))
    target.get_logger = lambda: logger

    if current_tcp_yaw_deg is None:
        target._current_tcp_pose_base = lambda: (None, "no /tcp_pose received")
    else:
        target._current_tcp_pose_base = lambda: (
            _pose_stamped_with_yaw(current_tcp_yaw_deg).pose,
            "tcp ok",
        )
    return target, logger


def _save_vision_waypoint(tmp_path, *, vision_yaw_deg, current_tcp_yaw_deg):
    target, logger = _make_handler_target(
        tmp_path,
        vision_yaw_deg=vision_yaw_deg,
        current_tcp_yaw_deg=current_tcp_yaw_deg,
    )
    req = SimpleNamespace(name="block_1", overwrite=True, source="vision:block_1")
    resp = SimpleNamespace(success=False, saved_pose=Pose())

    out = ExtControlNode._on_save_waypoint(target, req, resp)

    assert out.success is True
    return out.saved_pose, target._waypoint_storage.load("block_1"), logger


def test_save_vision_waypoint_flips_to_symmetric_yaw_near_negative_tcp(tmp_path):
    saved_pose, saved_data, logger = _save_vision_waypoint(
        tmp_path,
        vision_yaw_deg=88.0,
        current_tcp_yaw_deg=-90.0,
    )

    assert _angle_delta_deg(_pose_yaw_deg(saved_pose), -92.0) < 0.001
    assert _angle_delta_deg(saved_data.orientation_rpy_deg[2], -92.0) < 0.001
    assert any("yaw_candidate=target+pi" in msg for msg in logger.infos)


def test_save_vision_waypoint_keeps_target_yaw_near_positive_tcp(tmp_path):
    saved_pose, saved_data, logger = _save_vision_waypoint(
        tmp_path,
        vision_yaw_deg=88.0,
        current_tcp_yaw_deg=90.0,
    )

    assert _angle_delta_deg(_pose_yaw_deg(saved_pose), 88.0) < 0.001
    assert _angle_delta_deg(saved_data.orientation_rpy_deg[2], 88.0) < 0.001
    assert any("yaw_candidate=target " in msg for msg in logger.infos)


def test_save_vision_waypoint_falls_back_to_vision_yaw_without_tcp(tmp_path):
    saved_pose, saved_data, logger = _save_vision_waypoint(
        tmp_path,
        vision_yaw_deg=88.0,
        current_tcp_yaw_deg=None,
    )

    assert _angle_delta_deg(_pose_yaw_deg(saved_pose), 88.0) < 0.001
    assert _angle_delta_deg(saved_data.orientation_rpy_deg[2], 88.0) < 0.001
    assert any("yaw_fallback" in msg for msg in logger.infos)
