"""frame_resolver.py의 resolve() dispatcher + _resolve_base_link 단위 테스트.

TF lookup이 필요한 _resolve_base / _resolve_tool은 통합 검증으로 위임 (TF mock
어려움). 본 단위 테스트는 dispatch 분기 로직 + 변환 없는 path(_resolve_base_link)의
tool0 offset 적용 정확성 회귀 방지.

ros2 launch 없이 dry test (anyio plugin 충돌 회피 위해 -p no:anyio 권장).
"""

from unittest.mock import MagicMock

import math
import pytest
from geometry_msgs.msg import Vector3

from ur5_ext_control.frame_resolver import FrameResolver


# ── fixtures ──────────────────────────────────────────────────────


@pytest.fixture
def resolver_no_offset():
    """tcp_offset=(0,0,0) — base_link path가 noop이 되는 케이스."""
    return FrameResolver(
        node=MagicMock(),
        base_frame="base_link",
        tcp_frame="tool0",
        tcp_offset_xyz_m=(0.0, 0.0, 0.0),
        tf_lookup_timeout_sec=0.1,
    )


@pytest.fixture
def resolver_with_offset():
    """tcp_offset=(0,0,178.9mm) — 178.9mm tool0→TCP offset 적용 케이스."""
    return FrameResolver(
        node=MagicMock(),
        base_frame="base_link",
        tcp_frame="tool0",
        tcp_offset_xyz_m=(0.0, 0.0, 0.1789),
        tf_lookup_timeout_sec=0.1,
    )


def _vec(x: float = 0.0, y: float = 0.0, z: float = 0.0) -> Vector3:
    v = Vector3()
    v.x, v.y, v.z = float(x), float(y), float(z)
    return v


# ── resolve() dispatcher ────────────────────────────────────────────


def test_resolve_base_link_dispatches_to_resolve_base_link(resolver_no_offset, monkeypatch):
    """resolve("base_link", ...) → _resolve_base_link 호출."""
    called = {}

    def fake(position_mm, rpy_deg):
        called["args"] = (position_mm, rpy_deg)
        return None, "fake"

    monkeypatch.setattr(resolver_no_offset, "_resolve_base_link", fake)
    out, msg = resolver_no_offset.resolve("base_link", _vec(1, 2, 3), _vec(0, 0, 0))
    assert msg == "fake"
    assert "args" in called


def test_resolve_self_base_alias_dispatches_to_base_link(resolver_no_offset, monkeypatch):
    """resolve(self._base, ...) — base_link alias → _resolve_base_link."""
    called = {}

    def fake(p, r):
        called["hit"] = True
        return None, "alias-ok"

    monkeypatch.setattr(resolver_no_offset, "_resolve_base_link", fake)
    _, msg = resolver_no_offset.resolve(resolver_no_offset._base, _vec(), _vec())
    assert msg == "alias-ok"
    assert called.get("hit") is True


def test_resolve_base_dispatches_to_resolve_base(resolver_no_offset, monkeypatch):
    """resolve("base", ...) → _resolve_base 호출 (TF 변환 path)."""
    called = {}

    def fake(p, r):
        called["hit"] = True
        return None, "base-ok"

    monkeypatch.setattr(resolver_no_offset, "_resolve_base", fake)
    _, msg = resolver_no_offset.resolve("base", _vec(), _vec())
    assert msg == "base-ok"
    assert called.get("hit") is True


def test_resolve_tool_dispatches_to_resolve_tool(resolver_no_offset, monkeypatch):
    """resolve("tool", ...) → _resolve_tool 호출."""
    called = {}

    def fake(p, r):
        called["hit"] = True
        return None, "tool-ok"

    monkeypatch.setattr(resolver_no_offset, "_resolve_tool", fake)
    _, msg = resolver_no_offset.resolve("tool", _vec(), _vec())
    assert msg == "tool-ok"
    assert called.get("hit") is True


def test_resolve_unsupported_returns_error(resolver_no_offset):
    """unsupported reference_frame → (None, error msg)."""
    pose, msg = resolver_no_offset.resolve("invalid_frame", _vec(), _vec())
    assert pose is None
    assert "unsupported" in msg
    assert "invalid_frame" in msg


# ── _resolve_base_link 직접 검증 ────────────────────────────────────


def test_resolve_base_link_no_offset_identity(resolver_no_offset):
    """tcp_offset=(0,0,0) → 입력 좌표 == 출력 좌표 (단위 변환 mm→m만)."""
    pose, msg = resolver_no_offset._resolve_base_link(
        _vec(400.0, -200.0, 300.0), _vec(0.0, 0.0, 0.0)
    )
    assert msg == "OK"
    assert pose is not None
    assert abs(pose.position.x - 0.4) < 1e-9
    assert abs(pose.position.y - (-0.2)) < 1e-9
    assert abs(pose.position.z - 0.3) < 1e-9
    # identity quaternion
    assert abs(pose.orientation.w - 1.0) < 1e-9


def test_resolve_base_link_with_offset_rotx_180(resolver_with_offset):
    """tcp_offset=(0,0,178.9mm) + rotX=180° → tool0이 TCP에서 +Z 178.9mm 아래로 내려간 자리.

    rotX=180°이면 tool z축이 world -z 방향. TCP target이 (x, y, z)라면
    tool0_pos = tcp_pos − R(tcp_quat) · (0, 0, 0.1789)
              = (x, y, z) − (0, 0, -0.1789)
              = (x, y, z + 0.1789)
    """
    pose, msg = resolver_with_offset._resolve_base_link(
        _vec(400.0, 0.0, 300.0), _vec(180.0, 0.0, 0.0)
    )
    assert msg == "OK"
    assert abs(pose.position.x - 0.4) < 1e-6
    assert abs(pose.position.y - 0.0) < 1e-6
    # tool0_z = tcp_z + 178.9mm = 0.3 + 0.1789
    assert abs(pose.position.z - (0.3 + 0.1789)) < 1e-6


def test_resolve_base_link_returns_pose_with_tool0_offset_applied(resolver_with_offset):
    """rot=identity(0,0,0) + tcp_offset=178.9mm → tool0_pos = tcp_pos − (0, 0, 0.1789).
    rot identity면 tool z축이 world +z, offset이 tcp에서 +z 178.9mm.
    tool0_pos = tcp_pos − (0, 0, +0.1789) = (x, y, z − 0.1789)
    """
    pose, _ = resolver_with_offset._resolve_base_link(
        _vec(400.0, 0.0, 300.0), _vec(0.0, 0.0, 0.0)
    )
    assert abs(pose.position.z - (0.3 - 0.1789)) < 1e-6
