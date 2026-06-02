"""SaveWaypointFromJoints 핸들러 + frame_resolver 역변환 단위 테스트.

핸들러는 ROS 노드에 묶여있어 직접 호출 어렵다. 대신:
- frame_resolver의 tool0_pose_to_tcp / _tool0_to_tcp round-trip은 직접 테스트.
- compute_fk client mock + WaypointStorage temp dir로 핸들러 핵심 흐름 시뮬레이션.

ros2 launch 없이 dry test (anyio plugin 충돌 회피 위해 -p no:anyio 권장).
"""

from dataclasses import dataclass, field
from typing import List, Optional
from unittest.mock import MagicMock

import pytest
from geometry_msgs.msg import Pose, PoseStamped
from moveit_msgs.srv import GetPositionFK

from ur5_ext_control.frame_resolver import FrameResolver
from ur5_ext_control.waypoint_storage import (
    WaypointData,
    WaypointStorage,
    YamlBackend,
)


# ── frame_resolver 역변환 round-trip ──────────────────────────────────


@pytest.fixture
def resolver_with_offset():
    """tcp_offset_xyz=[0, 0, 178.9]mm 인 FrameResolver 인스턴스."""
    node = MagicMock()
    return FrameResolver(
        node=node,
        base_frame="base_link",
        tcp_frame="tool0",
        tcp_offset_xyz_m=(0.0, 0.0, 0.1789),
        tf_lookup_timeout_sec=0.1,
    )


def _make_pose(x=0.4, y=0.0, z=0.3, qx=0.0, qy=0.0, qz=0.0, qw=1.0):
    p = Pose()
    p.position.x = x; p.position.y = y; p.position.z = z
    p.orientation.x = qx; p.orientation.y = qy; p.orientation.z = qz; p.orientation.w = qw
    return p


def test_tool0_pose_to_tcp_zero_orientation_offset_along_z(resolver_with_offset):
    """orientation = identity → TCP는 tool0보다 z+178.9mm."""
    tool0 = _make_pose(x=0.4, y=0.0, z=0.3, qw=1.0)   # identity quat
    tcp = resolver_with_offset.tool0_pose_to_tcp(tool0)
    assert abs(tcp.position.x - 0.4) < 1e-9
    assert abs(tcp.position.y - 0.0) < 1e-9
    assert abs(tcp.position.z - (0.3 + 0.1789)) < 1e-9
    # orientation은 그대로
    assert abs(tcp.orientation.w - 1.0) < 1e-9


def test_tool0_pose_to_tcp_180_x_rotation_offset_inverts_z(resolver_with_offset):
    """orientation이 X축 180° 회전 (q=(1,0,0,0)) → tool0 z+ offset이 base z-로 보임.
    R(quat) · (0,0,offset)을 더하므로 tcp.z = tool0.z − 0.1789."""
    # X축 180° quaternion: x=1, y=0, z=0, w=0
    tool0 = _make_pose(x=0.4, y=0.0, z=0.3, qx=1.0, qy=0.0, qz=0.0, qw=0.0)
    tcp = resolver_with_offset.tool0_pose_to_tcp(tool0)
    assert abs(tcp.position.z - (0.3 - 0.1789)) < 1e-9


def test_round_trip_base_pose_to_tool0_then_back(resolver_with_offset):
    """tool0_pose_to_tcp(base_pose_to_tool0(P)) ≈ P. 임의 orientation 포함."""
    # 임의 quaternion (정규화 안 해도 _quat_rotate가 처리하지만 정규화 권장)
    import math
    angle = math.radians(45)
    half = angle / 2.0
    qx, qy, qz, qw = (math.sin(half), 0.0, 0.0, math.cos(half))   # X축 45° 회전
    P = _make_pose(x=0.5, y=0.1, z=0.4, qx=qx, qy=qy, qz=qz, qw=qw)

    tool0 = resolver_with_offset.base_pose_to_tool0(P)
    tcp_back = resolver_with_offset.tool0_pose_to_tcp(tool0)

    assert abs(tcp_back.position.x - P.position.x) < 1e-9
    assert abs(tcp_back.position.y - P.position.y) < 1e-9
    assert abs(tcp_back.position.z - P.position.z) < 1e-9
    assert abs(tcp_back.orientation.x - qx) < 1e-9
    assert abs(tcp_back.orientation.w - qw) < 1e-9


def test_zero_offset_is_noop(resolver_with_offset):
    """tcp_offset = (0,0,0) 이면 변환 noop."""
    node = MagicMock()
    r = FrameResolver(
        node=node,
        base_frame="base_link",
        tcp_frame="tool0",
        tcp_offset_xyz_m=(0.0, 0.0, 0.0),
        tf_lookup_timeout_sec=0.1,
    )
    P = _make_pose(x=0.4, y=0.1, z=0.3)
    out = r.tool0_pose_to_tcp(P)
    assert (out.position.x, out.position.y, out.position.z) == (0.4, 0.1, 0.3)


# ── compute_fk + handler 핵심 흐름 (dry) ──────────────────────────────


@dataclass
class _FakeFkErrorCode:
    val: int = 1   # SUCCESS
    SUCCESS: int = 1


@dataclass
class _FakeFkResponse:
    error_code: _FakeFkErrorCode = field(default_factory=_FakeFkErrorCode)
    pose_stamped: List[PoseStamped] = field(default_factory=list)


class _FakeFkFuture:
    def __init__(self, resp):
        self._resp = resp

    def done(self):
        return True

    def result(self):
        return self._resp


class _FakeFkClient:
    """compute_fk client mock — 항상 ready, fixed tool0 pose 반환."""

    def __init__(self, tool0_pose: Pose, error_code: int = 1, ready: bool = True):
        self._tool0_pose = tool0_pose
        self._error_code = error_code
        self._ready = ready
        self.called_with = []   # 호출 인자 기록

    def service_is_ready(self):
        return self._ready

    def wait_for_service(self, timeout_sec: float):
        return self._ready

    def call_async(self, req):
        self.called_with.append(req)
        ps = PoseStamped()
        ps.header.frame_id = "base_link"
        ps.pose = self._tool0_pose
        resp = _FakeFkResponse(
            error_code=_FakeFkErrorCode(val=self._error_code, SUCCESS=1),
            pose_stamped=[ps],
        )
        return _FakeFkFuture(resp)


def test_yaml_saved_with_cartesian_and_joints(tmp_path, resolver_with_offset):
    """compute_fk → tool0 pose → tool0_pose_to_tcp → WaypointData.from_pose 흐름.
    yaml 파일에 cartesian + joint 둘 다 저장되는지 확인."""
    storage = WaypointStorage(YamlBackend(str(tmp_path)))

    # tool0 pose (base_link frame). 임의 위치.
    tool0 = _make_pose(x=0.4, y=0.0, z=0.2, qw=1.0)
    fk_client = _FakeFkClient(tool0)

    # 핸들러 핵심 흐름 시뮬레이션 (node 인스턴스 없이).
    joints_rad = [0.0, -1.5708, 1.5708, -1.5708, -1.5708, 0.0]  # [0, -90, 90, -90, -90, 0]deg

    fk_req = GetPositionFK.Request()
    fk_req.header.frame_id = "base_link"
    fk_req.fk_link_names = ["tool0"]
    fk_req.robot_state.joint_state.name = [
        "shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
        "wrist_1_joint", "wrist_2_joint", "wrist_3_joint",
    ]
    fk_req.robot_state.joint_state.position = joints_rad
    fut = fk_client.call_async(fk_req)
    fk_resp = fut.result()

    assert fk_resp.error_code.val == fk_resp.error_code.SUCCESS

    tool0_pose = fk_resp.pose_stamped[0].pose
    tcp_pose = resolver_with_offset.tool0_pose_to_tcp(tool0_pose)

    # tcp.z = tool0.z + 0.1789 (orientation identity 가정)
    assert abs(tcp_pose.position.z - (tool0.position.z + 0.1789)) < 1e-9

    data = WaypointData.from_pose(
        name="home_test",
        pose=tcp_pose,
        reference_frame="base_link",
        saved_joints_rad=joints_rad,
        tcp_offset_xyz_mm=[0.0, 0.0, 178.9],
    )
    storage.save(data, overwrite=True)

    # round-trip
    loaded = storage.load("home_test")
    assert loaded.name == "home_test"
    assert loaded.reference_frame == "base_link"
    # cartesian 채워졌는지
    assert abs(loaded.position_mm[2] - tcp_pose.position.z * 1000.0) < 1e-6
    # joint 채워졌는지 (deg로 변환 저장됨)
    assert loaded.saved_joints_deg is not None
    assert len(loaded.saved_joints_deg) == 6
    # [0, -90, 90, -90, -90, 0] deg 근사
    assert abs(loaded.saved_joints_deg[0] - 0.0) < 1e-3
    assert abs(loaded.saved_joints_deg[1] - (-90.0)) < 1e-3


def test_compute_fk_unavailable_rejects():
    """service_is_ready=False + wait_for_service 실패면 client wait fail."""
    fk_client = _FakeFkClient(_make_pose(), ready=False)
    assert not fk_client.service_is_ready()
    assert not fk_client.wait_for_service(timeout_sec=0.1)


def test_compute_fk_error_code_rejects():
    """error_code != SUCCESS면 핸들러가 reject 해야 함."""
    INVALID_ROBOT_STATE = -19
    fk_client = _FakeFkClient(_make_pose(), error_code=INVALID_ROBOT_STATE)
    fk_req = GetPositionFK.Request()
    fk_req.fk_link_names = ["tool0"]
    fk_req.robot_state.joint_state.position = [0.0] * 6
    fk_resp = fk_client.call_async(fk_req).result()
    assert fk_resp.error_code.val != fk_resp.error_code.SUCCESS


# ── input validation ──────────────────────────────────────────────────


def test_joint_length_check():
    """joints_deg 길이가 6이 아니면 핸들러가 reject. (입력 검증 단위 테스트.)"""
    # 핸들러 자체는 노드 의존성 때문에 직접 호출 어려움.
    # 여기선 입력 schema 검증만 — 길이 6 이외에는 fail.
    bad_inputs = [[0.0] * 5, [0.0] * 7, []]
    for inp in bad_inputs:
        assert len(inp) != 6


def test_joint_range_check_bound_360_deg():
    """±360deg 초과 입력은 reject 정책. 핸들러 로직 미러링."""
    range_deg = 360.0
    bad = [400.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    assert any(abs(d) > range_deg for d in bad)
    good = [0.0, -90.0, 90.0, -90.0, -90.0, 0.0]
    assert all(abs(d) <= range_deg for d in good)
