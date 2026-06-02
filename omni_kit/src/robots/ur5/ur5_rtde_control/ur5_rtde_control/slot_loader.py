"""Slot 정의(YAML) 로더.

config/slots.yaml 형식:
    approach_offset_m: 0.03
    pick_slots:
      pick_1: { joint: [j0, j1, j2, j3, j4, j5] }
      ...
    place_slots:
      place_1: { joint: [...] }
      ...
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import yaml


# UR5 joint 이름 표준 순서 (모든 패키지 모듈이 이 순서로 통일)
JOINT_NAMES: List[str] = [
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint",
]


@dataclass
class Slot:
    name: str
    joint: List[float]   # 6개, JOINT_NAMES 순서 (rad)


@dataclass
class SlotConfig:
    approach_offset_m: float
    pick_slots: Dict[str, Slot]     # name -> Slot
    place_slots: Dict[str, Slot]
    test_slots: Dict[str, Slot]     # 안전 테스트 위치 (책상에서 여유 큰 곳)

    def all_slots(self) -> Dict[str, Slot]:
        return {**self.pick_slots, **self.place_slots, **self.test_slots}

    def get(self, name: str) -> Slot:
        slots = self.all_slots()
        if name not in slots:
            raise KeyError(
                f"Unknown slot: {name!r}. Available: {sorted(slots.keys())}"
            )
        return slots[name]

    def update_slot(self, name: str, joint: List[float]) -> None:
        """슬롯 joint 갱신 (메모리 only — yaml 저장은 save_slots 별도 호출)."""
        if len(joint) != 6:
            raise ValueError(f"joint는 6개 값 필요 (got {len(joint)})")
        if name in self.pick_slots:
            self.pick_slots[name] = Slot(name=name, joint=[float(v) for v in joint])
        elif name in self.place_slots:
            self.place_slots[name] = Slot(name=name, joint=[float(v) for v in joint])
        elif name in self.test_slots:
            self.test_slots[name] = Slot(name=name, joint=[float(v) for v in joint])
        else:
            raise KeyError(
                f"Unknown slot: {name!r}. Available: {sorted(self.all_slots().keys())}"
            )


def _parse_section(section: dict) -> Dict[str, Slot]:
    out: Dict[str, Slot] = {}
    for name, body in (section or {}).items():
        joint = body.get("joint")
        if joint is None or len(joint) != 6:
            raise ValueError(f"Slot {name!r}: joint 필드는 6개 값이어야 한다 (got {joint!r})")
        out[name] = Slot(name=name, joint=[float(v) for v in joint])
    return out


def load_slots(yaml_path: str | Path) -> SlotConfig:
    path = Path(yaml_path)
    with path.open("r") as f:
        data = yaml.safe_load(f) or {}

    return SlotConfig(
        approach_offset_m=float(data.get("approach_offset_m", 0.03)),
        pick_slots=_parse_section(data.get("pick_slots", {})),
        place_slots=_parse_section(data.get("place_slots", {})),
        test_slots=_parse_section(data.get("test_slots", {})),
    )


def save_slots(yaml_path: str | Path, config: SlotConfig) -> None:
    """SlotConfig를 YAML에 저장 (record 명령 후 영구화)."""
    path = Path(yaml_path)
    out = {
        "approach_offset_m": config.approach_offset_m,
        "pick_slots": {
            name: {"joint": list(slot.joint)}
            for name, slot in config.pick_slots.items()
        },
        "place_slots": {
            name: {"joint": list(slot.joint)}
            for name, slot in config.place_slots.items()
        },
        "test_slots": {
            name: {"joint": list(slot.joint)}
            for name, slot in config.test_slots.items()
        },
    }
    with path.open("w") as f:
        yaml.safe_dump(out, f, default_flow_style=False, sort_keys=False)
