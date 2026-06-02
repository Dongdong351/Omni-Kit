"""WaypointStorage — base frame TCP pose를 yaml 파일로 저장/로드.

backend는 ABC로 추상화. v1은 YamlBackend (디렉토리 안 `<name>.yaml`).
추후 DatabaseBackend로 swap 가능 (사용자 결정사항: 향후 DB 연동 인지).

저장 형식 (RPY deg, position mm) — 사람이 yaml 직접 편집 가능:

    schema_version: 1
    name: B
    reference_frame: base
    position_mm: [400.0, 50.0, 250.0]
    orientation_rpy_deg: [180.0, 0.0, 0.0]
    saved_joints_deg: [12.5, -85.3, 92.1, -98.7, -90.0, 12.4]   # optional, 참고용
    tcp_offset_xyz_mm: [0.0, 0.0, 178.9]                         # 저장 당시 노드 파라미터
    saved_at: "2026-05-07T14:32:11Z"
    approach_offset_mm: [0.0, 0.0, 50.0]                         # optional, default approach

name 검증: `^[A-Za-z0-9_-]{1,64}$`. `../` 같은 path traversal 차단.
"""

from __future__ import annotations

import os
import re
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

import yaml
from geometry_msgs.msg import Pose

from .units import deg_to_rad, quat_to_rpy, rad_to_deg, rpy_to_quat


SCHEMA_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_name(name: str) -> None:
    """waypoint name 검증. 부적합 시 ValueError. path traversal 차단 + 안전 문자만."""
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ValueError(
            f"invalid waypoint name {name!r} — must match {_NAME_RE.pattern}"
        )


@dataclass
class WaypointData:
    """저장/로드되는 waypoint 데이터.

    position은 mm, orientation은 RPY deg (사람 편집 용이).
    실행 시점에 base frame Pose로 변환 (`to_pose`).
    """

    name: str
    position_mm: List[float]
    orientation_rpy_deg: List[float]
    reference_frame: str = "base"
    saved_joints_deg: List[float] = field(default_factory=list)
    tcp_offset_xyz_mm: List[float] = field(default_factory=list)
    approach_offset_mm: Optional[List[float]] = None
    saved_at: str = ""

    def to_pose(self) -> Pose:
        """yaml 데이터 → geometry_msgs/Pose (m + quaternion)."""
        pose = Pose()
        pose.position.x = float(self.position_mm[0]) / 1000.0
        pose.position.y = float(self.position_mm[1]) / 1000.0
        pose.position.z = float(self.position_mm[2]) / 1000.0
        roll, pitch, yaw = (
            deg_to_rad(self.orientation_rpy_deg[0]),
            deg_to_rad(self.orientation_rpy_deg[1]),
            deg_to_rad(self.orientation_rpy_deg[2]),
        )
        qx, qy, qz, qw = rpy_to_quat(roll, pitch, yaw)
        pose.orientation.x = qx
        pose.orientation.y = qy
        pose.orientation.z = qz
        pose.orientation.w = qw
        return pose

    @classmethod
    def from_pose(
        cls,
        name: str,
        pose: Pose,
        reference_frame: str = "base",
        saved_joints_rad: Optional[List[float]] = None,
        tcp_offset_xyz_mm: Optional[List[float]] = None,
        approach_offset_mm: Optional[List[float]] = None,
    ) -> "WaypointData":
        roll, pitch, yaw = quat_to_rpy(
            pose.orientation.x, pose.orientation.y,
            pose.orientation.z, pose.orientation.w,
        )
        return cls(
            name=name,
            position_mm=[
                pose.position.x * 1000.0,
                pose.position.y * 1000.0,
                pose.position.z * 1000.0,
            ],
            orientation_rpy_deg=[rad_to_deg(roll), rad_to_deg(pitch), rad_to_deg(yaw)],
            reference_frame=reference_frame,
            saved_joints_deg=[rad_to_deg(j) for j in (saved_joints_rad or [])],
            tcp_offset_xyz_mm=list(tcp_offset_xyz_mm or []),
            approach_offset_mm=list(approach_offset_mm) if approach_offset_mm else None,
            saved_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        )

    def to_dict(self) -> dict:
        d = {
            "schema_version": SCHEMA_VERSION,
            "name": self.name,
            "reference_frame": self.reference_frame,
            "position_mm": [float(x) for x in self.position_mm],
            "orientation_rpy_deg": [float(x) for x in self.orientation_rpy_deg],
            "saved_joints_deg": [float(x) for x in self.saved_joints_deg],
            "tcp_offset_xyz_mm": [float(x) for x in self.tcp_offset_xyz_mm],
            "saved_at": self.saved_at,
        }
        if self.approach_offset_mm is not None:
            d["approach_offset_mm"] = [float(x) for x in self.approach_offset_mm]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "WaypointData":
        approach = d.get("approach_offset_mm")
        return cls(
            name=str(d["name"]),
            position_mm=[float(x) for x in d["position_mm"]],
            orientation_rpy_deg=[float(x) for x in d["orientation_rpy_deg"]],
            reference_frame=str(d.get("reference_frame", "base")),
            saved_joints_deg=[float(x) for x in d.get("saved_joints_deg", [])],
            tcp_offset_xyz_mm=[float(x) for x in d.get("tcp_offset_xyz_mm", [])],
            approach_offset_mm=[float(x) for x in approach] if approach else None,
            saved_at=str(d.get("saved_at", "")),
        )


class WaypointBackend(ABC):
    """Backend 인터페이스. v1은 YamlBackend, 추후 DB backend swap 대비."""

    @abstractmethod
    def save(self, data: WaypointData, overwrite: bool) -> None: ...

    @abstractmethod
    def load(self, name: str) -> WaypointData: ...

    @abstractmethod
    def list_names(self) -> List[str]: ...

    @abstractmethod
    def delete(self, name: str) -> bool: ...

    @abstractmethod
    def exists(self, name: str) -> bool: ...


class YamlBackend(WaypointBackend):
    """디렉토리 기반 yaml 파일 backend. atomic write (tmp + rename)."""

    def __init__(self, directory: str) -> None:
        self._dir = os.path.abspath(os.path.expanduser(directory))
        os.makedirs(self._dir, exist_ok=True)
        # write 권한 미리 검증 — 권한 없으면 노드 init에서 명시 에러로 빠르게 실패.
        if not os.access(self._dir, os.W_OK):
            raise PermissionError(f"waypoints directory not writable: {self._dir}")

    @property
    def directory(self) -> str:
        return self._dir

    def _path(self, name: str) -> str:
        validate_name(name)
        return os.path.join(self._dir, f"{name}.yaml")

    def exists(self, name: str) -> bool:
        return os.path.isfile(self._path(name))

    def save(self, data: WaypointData, overwrite: bool) -> None:
        path = self._path(data.name)
        if os.path.exists(path) and not overwrite:
            raise FileExistsError(f"waypoint {data.name!r} exists (overwrite=False)")
        # atomic write: tmp → rename. 중간 crash 시 기존 파일 보존.
        fd, tmp = tempfile.mkstemp(prefix=f".{data.name}.", suffix=".yaml.tmp", dir=self._dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                yaml.safe_dump(data.to_dict(), f, sort_keys=False, allow_unicode=True)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self, name: str) -> WaypointData:
        path = self._path(name)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"waypoint {name!r} not found at {path}")
        with open(path, "r", encoding="utf-8") as f:
            d = yaml.safe_load(f)
        if not isinstance(d, dict):
            raise ValueError(f"waypoint {name!r} yaml is not a mapping")
        return WaypointData.from_dict(d)

    def list_names(self) -> List[str]:
        try:
            entries = os.listdir(self._dir)
        except FileNotFoundError:
            return []
        names = [
            os.path.splitext(e)[0]
            for e in entries
            if e.endswith(".yaml") and not e.startswith(".")
        ]
        return sorted(names)

    def delete(self, name: str) -> bool:
        path = self._path(name)
        try:
            os.unlink(path)
            return True
        except FileNotFoundError:
            return False


class WaypointStorage:
    """Facade — node에서 사용하는 단일 진입점. backend 추상화."""

    def __init__(self, backend: WaypointBackend) -> None:
        self._backend = backend

    def save(self, data: WaypointData, overwrite: bool) -> None:
        validate_name(data.name)
        self._backend.save(data, overwrite)

    def load(self, name: str) -> WaypointData:
        validate_name(name)
        return self._backend.load(name)

    def list_names(self) -> List[str]:
        return self._backend.list_names()

    def delete(self, name: str) -> bool:
        validate_name(name)
        return self._backend.delete(name)

    def exists(self, name: str) -> bool:
        validate_name(name)
        return self._backend.exists(name)
