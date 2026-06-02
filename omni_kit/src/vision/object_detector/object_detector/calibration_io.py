from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from object_detector.transforms import Transform, transform_from_mapping


MEASURED_STATUS = "measured"
PENDING_STATUSES = {"pending_measurement", "placeholder", "estimated"}


@dataclass(frozen=True)
class HandEyeCalibration:
    parent_frame: str
    child_frame: str
    transform: Transform
    status: str = MEASURED_STATUS
    metadata: dict[str, Any] = field(default_factory=dict)


def read_yaml_file(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def write_yaml_file(path: str | Path, data: Any) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def _root_mapping(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("calibration YAML must contain a mapping.")
    root = data.get("hand_eye_calibration", data)
    if not isinstance(root, dict):
        raise ValueError("hand_eye_calibration must be a mapping.")
    return root


def parse_hand_eye_calibration(data: Any, *, require_measured: bool = True) -> HandEyeCalibration:
    root = _root_mapping(data)
    parent_frame = str(root.get("parent_frame", "tool0")).strip()
    child_frame = str(root.get("child_frame", "camera_color_optical_frame")).strip()
    status = str(root.get("status", "")).strip()

    if not parent_frame:
        raise ValueError("parent_frame must not be empty.")
    if not child_frame:
        raise ValueError("child_frame must not be empty.")
    if not status:
        raise ValueError("status must be set to measured or an explicit pending status.")
    if require_measured and status != MEASURED_STATUS:
        raise ValueError(f"calibration status is {status!r}; expected 'measured'.")
    if status != MEASURED_STATUS and status not in PENDING_STATUSES:
        raise ValueError(f"unsupported calibration status: {status!r}")

    transform = transform_from_mapping(root, field_name="hand_eye_calibration")
    metadata = {
        key: value
        for key, value in root.items()
        if key not in {"parent_frame", "child_frame", "status", "translation_m", "rotation_xyzw", "rotation_matrix", "matrix", "matrix4x4"}
    }
    return HandEyeCalibration(
        parent_frame=parent_frame,
        child_frame=child_frame,
        transform=transform,
        status=status,
        metadata=metadata,
    )


def load_hand_eye_calibration(
    path: str | Path,
    *,
    require_measured: bool = True,
) -> HandEyeCalibration:
    return parse_hand_eye_calibration(read_yaml_file(path), require_measured=require_measured)


def hand_eye_calibration_to_dict(calibration: HandEyeCalibration) -> dict[str, Any]:
    root: dict[str, Any] = {
        "parent_frame": calibration.parent_frame,
        "child_frame": calibration.child_frame,
        **calibration.transform.as_yaml_fields(),
        "status": calibration.status,
    }
    root.update(calibration.metadata)
    return {"hand_eye_calibration": root}


def write_hand_eye_calibration(path: str | Path, calibration: HandEyeCalibration) -> None:
    write_yaml_file(path, hand_eye_calibration_to_dict(calibration))


def measured_calibration_dict(
    transform: Transform,
    *,
    parent_frame: str = "tool0",
    child_frame: str = "camera_color_optical_frame",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root: dict[str, Any] = {
        "parent_frame": parent_frame,
        "child_frame": child_frame,
        **transform.as_yaml_fields(),
        "status": MEASURED_STATUS,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    if metadata:
        root.update(metadata)
    return {"hand_eye_calibration": root}
