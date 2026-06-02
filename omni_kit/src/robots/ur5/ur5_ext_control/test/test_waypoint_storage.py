"""waypoint_storage 단위 테스트 — yaml round-trip + name validation + atomic write."""

import os
import tempfile

import pytest
from geometry_msgs.msg import Pose

from ur5_ext_control.waypoint_storage import (
    WaypointData,
    WaypointStorage,
    YamlBackend,
    validate_name,
)


def test_validate_name_accepts_safe_strings():
    validate_name("A")
    validate_name("home")
    validate_name("pickup_b")
    validate_name("home-1")
    validate_name("a" * 64)


def test_validate_name_rejects_invalid():
    for bad in [
        "",
        "a/b",       # path separator
        "../etc",    # path traversal
        " a",
        "a ",
        "한글",      # 비-ASCII
        ".dotted",
        "a" * 65,    # too long
    ]:
        with pytest.raises(ValueError):
            validate_name(bad)


def _sample_pose() -> Pose:
    p = Pose()
    p.position.x = 0.4
    p.position.y = 0.05
    p.position.z = 0.25
    # roll=180deg → quat (1, 0, 0, 0). units.rpy_to_quat과 일치 검증.
    p.orientation.x = 1.0
    p.orientation.y = 0.0
    p.orientation.z = 0.0
    p.orientation.w = 0.0
    return p


def test_from_pose_round_trip(tmp_path):
    pose = _sample_pose()
    data = WaypointData.from_pose(
        "test1", pose,
        saved_joints_rad=[0.1, -1.5, 1.6, -1.7, -1.5, 0.2],
        tcp_offset_xyz_mm=[0.0, 0.0, 178.9],
    )
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)
    storage.save(data, overwrite=False)

    loaded = storage.load("test1")
    assert loaded.name == "test1"
    assert loaded.reference_frame == "base"
    assert loaded.position_mm == pytest.approx([400.0, 50.0, 250.0])
    # roll=180deg ± 부호 (yaw가 180으로 나올 수도 있는 등가 표현 가능)
    assert abs(abs(loaded.orientation_rpy_deg[0]) - 180.0) < 1e-3 or abs(loaded.orientation_rpy_deg[0]) < 1e-3
    assert loaded.tcp_offset_xyz_mm == pytest.approx([0.0, 0.0, 178.9])

    pose2 = loaded.to_pose()
    # quaternion sign flip은 같은 회전 — abs로 비교.
    assert abs(pose2.position.x - pose.position.x) < 1e-9
    assert abs(pose2.position.y - pose.position.y) < 1e-9
    assert abs(pose2.position.z - pose.position.z) < 1e-9
    assert abs(abs(pose2.orientation.x) - abs(pose.orientation.x)) < 1e-6
    assert abs(abs(pose2.orientation.w) - abs(pose.orientation.w)) < 1e-6


def test_overwrite_false_raises(tmp_path):
    pose = _sample_pose()
    data = WaypointData.from_pose("dup", pose)
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)
    storage.save(data, overwrite=False)

    with pytest.raises(FileExistsError):
        storage.save(data, overwrite=False)
    # overwrite=True는 통과
    storage.save(data, overwrite=True)


def test_list_names_sorted(tmp_path):
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)
    for name in ["zebra", "apple", "mango"]:
        storage.save(WaypointData.from_pose(name, _sample_pose()), overwrite=False)
    assert storage.list_names() == ["apple", "mango", "zebra"]


def test_delete(tmp_path):
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)
    storage.save(WaypointData.from_pose("tmp", _sample_pose()), overwrite=False)
    assert storage.exists("tmp")
    assert storage.delete("tmp") is True
    assert not storage.exists("tmp")
    # 존재하지 않는 이름 delete는 False (idempotent).
    assert storage.delete("tmp") is False


def test_atomic_write_no_partial_file(tmp_path):
    """중간 .tmp 파일이 list_names에 노출되지 않음."""
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)
    storage.save(WaypointData.from_pose("real", _sample_pose()), overwrite=False)

    # 모의 .tmp 파일 — 이전 crash 잔재 시뮬레이션.
    tmp_file = os.path.join(str(tmp_path), ".real.abc123.yaml.tmp")
    with open(tmp_file, "w") as f:
        f.write("partial: content\n")

    names = storage.list_names()
    assert names == ["real"]   # .tmp 파일은 제외 (dot prefix)


def test_approach_offset_optional(tmp_path):
    backend = YamlBackend(str(tmp_path))
    storage = WaypointStorage(backend)

    no_off = WaypointData.from_pose("no_off", _sample_pose())
    with_off = WaypointData.from_pose("with_off", _sample_pose(), approach_offset_mm=[0, 0, 50])

    storage.save(no_off, overwrite=False)
    storage.save(with_off, overwrite=False)

    assert storage.load("no_off").approach_offset_mm is None
    assert storage.load("with_off").approach_offset_mm == [0.0, 0.0, 50.0]


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root는 모든 디렉토리에 write 가능 — 권한 검사 우회됨",
)
def test_directory_not_writable_raises(tmp_path):
    """write 권한 없는 디렉토리에 backend 생성 시 PermissionError."""
    ro_dir = tmp_path / "ro"
    ro_dir.mkdir()
    os.chmod(str(ro_dir), 0o555)
    try:
        with pytest.raises(PermissionError):
            YamlBackend(str(ro_dir))
    finally:
        os.chmod(str(ro_dir), 0o755)  # cleanup
