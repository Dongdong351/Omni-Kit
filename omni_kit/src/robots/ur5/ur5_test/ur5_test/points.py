"""test_points.yaml 로더/세이버.

HOME, POINT_A, POINT_B, POINT_C 4개의 고정 지점을 joint(6) + TCP(6)로 보관.
moveJ/servoJ/speedJ는 joint를, moveL/moveP/moveC/servoL/speedL는 TCP를 사용.
"""

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class Waypoint:
    joint: Optional[list[float]] = None  # 6 floats (rad)
    tcp:   Optional[list[float]] = None  # 6 floats (m, rad axis-angle)

    def is_defined(self) -> bool:
        return self.joint is not None and self.tcp is not None


@dataclass
class TestPoints:
    home:    Waypoint = field(default_factory=Waypoint)
    point_a: Waypoint = field(default_factory=Waypoint)
    point_b: Waypoint = field(default_factory=Waypoint)
    point_c: Waypoint = field(default_factory=Waypoint)

    LABELS = ("home", "point_a", "point_b", "point_c")

    def get(self, label: str) -> Waypoint:
        if label not in self.LABELS:
            raise KeyError(f"unknown waypoint label: {label}")
        return getattr(self, label)

    def set(self, label: str, joint: list[float], tcp: list[float]) -> None:
        if label not in self.LABELS:
            raise KeyError(f"unknown waypoint label: {label}")
        setattr(self, label, Waypoint(joint=list(joint), tcp=list(tcp)))


def load(yaml_path: str | Path) -> TestPoints:
    path = Path(yaml_path)
    if not path.exists():
        raise FileNotFoundError(f"test_points yaml not found: {path}")
    with path.open("r") as fh:
        raw = yaml.safe_load(fh) or {}
    pts = TestPoints()
    for label in TestPoints.LABELS:
        entry = raw.get(label) or {}
        wp = Waypoint(
            joint=entry.get("joint"),
            tcp=entry.get("tcp"),
        )
        setattr(pts, label, wp)
    return pts


def save(yaml_path: str | Path, points: TestPoints) -> None:
    path = Path(yaml_path)
    out = {label: asdict(getattr(points, label)) for label in TestPoints.LABELS}
    with path.open("w") as fh:
        yaml.safe_dump(out, fh, default_flow_style=False, sort_keys=False)


def require_defined(pts: TestPoints, label: str) -> Waypoint:
    wp = pts.get(label)
    if not wp.is_defined():
        raise ValueError(
            f"waypoint '{label}' is not defined yet — capture with C key first"
        )
    return wp
