from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from object_detector.calibration_io import read_yaml_file
from object_detector.checkerboard import (
    CameraIntrinsics,
    CheckerboardSpec,
    estimate_checkerboard_pose,
    estimate_pose_from_points,
    parse_camera_intrinsics,
)
from object_detector.transforms import (
    Transform,
    average_quaternion_xyzw,
    rotation_angle_deg,
    transform_from_mapping,
)
from object_detector.ur5_kinematics import JOINT_NAMES, base_to_tool0_from_joints


@dataclass(frozen=True)
class CalibrationSample:
    sample_id: str
    base_to_tool0: Transform
    camera_to_target: Transform
    joint_positions_rad: tuple[float, ...] | None = None
    reprojection_error_px: float | None = None
    target_source: str = "transform"


HAND_EYE_METHODS = {
    "TSAI": "CALIB_HAND_EYE_TSAI",
    "PARK": "CALIB_HAND_EYE_PARK",
    "HORAUD": "CALIB_HAND_EYE_HORAUD",
    "ANDREFF": "CALIB_HAND_EYE_ANDREFF",
    "DANIILIDIS": "CALIB_HAND_EYE_DANIILIDIS",
}


def _require_cv2_numpy():
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required to solve hand-eye calibration.") from exc
    return cv2, np


def _hand_eye_method(cv2, method: str) -> int:
    key = method.upper()
    if key not in HAND_EYE_METHODS:
        valid = ", ".join(sorted(HAND_EYE_METHODS))
        raise ValueError(f"unknown hand-eye method {method!r}; expected one of: {valid}")
    return getattr(cv2, HAND_EYE_METHODS[key])


def solve_hand_eye(samples: Sequence[CalibrationSample], *, method: str = "TSAI") -> Transform:
    if len(samples) < 3:
        raise ValueError("at least 3 calibration samples are required; 10-20 diverse samples are recommended.")

    cv2, np = _require_cv2_numpy()
    rotations_gripper_to_base = []
    translations_gripper_to_base = []
    rotations_target_to_camera = []
    translations_target_to_camera = []

    for sample in samples:
        rotations_gripper_to_base.append(np.asarray(sample.base_to_tool0.rotation, dtype=np.float64))
        translations_gripper_to_base.append(np.asarray(sample.base_to_tool0.translation, dtype=np.float64).reshape(3, 1))
        rotations_target_to_camera.append(np.asarray(sample.camera_to_target.rotation, dtype=np.float64))
        translations_target_to_camera.append(np.asarray(sample.camera_to_target.translation, dtype=np.float64).reshape(3, 1))

    rotation_camera_to_gripper, translation_camera_to_gripper = cv2.calibrateHandEye(
        rotations_gripper_to_base,
        translations_gripper_to_base,
        rotations_target_to_camera,
        translations_target_to_camera,
        method=_hand_eye_method(cv2, method),
    )
    return Transform.from_rotation_translation(
        rotation_camera_to_gripper.tolist(),
        translation_camera_to_gripper.reshape(3).tolist(),
    )


def base_target_poses(samples: Sequence[CalibrationSample], tool0_to_camera: Transform) -> list[Transform]:
    return [
        sample.base_to_tool0.compose(tool0_to_camera).compose(sample.camera_to_target)
        for sample in samples
    ]


def _target_pose_deviations(
    samples: Sequence[CalibrationSample],
    tool0_to_camera: Transform,
) -> tuple[list[Transform], tuple[float, float, float], list[float], list[float]]:
    poses = base_target_poses(samples, tool0_to_camera)
    if not poses:
        return [], (0.0, 0.0, 0.0), [], []

    mean_translation = tuple(
        sum(pose.translation[index] for pose in poses) / len(poses)
        for index in range(3)
    )
    translation_deviations = [
        math.sqrt(
            sum((pose.translation[index] - mean_translation[index]) ** 2 for index in range(3))
        )
        for pose in poses
    ]
    mean_rotation = average_quaternion_xyzw(pose.quaternion_xyzw() for pose in poses)
    mean_pose = Transform.from_quaternion_translation(mean_rotation, mean_translation)
    rotation_deviations = [rotation_angle_deg(mean_pose, pose) for pose in poses]
    return poses, mean_translation, translation_deviations, rotation_deviations


def _rms(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return math.sqrt(sum(value * value for value in values) / len(values))


def sample_quality_report(samples: Sequence[CalibrationSample], tool0_to_camera: Transform) -> list[dict[str, Any]]:
    _, _, translation_deviations, rotation_deviations = _target_pose_deviations(samples, tool0_to_camera)
    translation_rms = _rms(translation_deviations)
    rotation_rms = _rms(rotation_deviations)
    reprojection_values = [
        float(sample.reprojection_error_px)
        for sample in samples
        if sample.reprojection_error_px is not None
    ]
    reprojection_rms = _rms(reprojection_values)

    report = []
    for index, sample in enumerate(samples):
        item: dict[str, Any] = {
            "id": sample.sample_id,
            "target_source": sample.target_source,
            "target_translation_deviation_m": float(translation_deviations[index]) if translation_deviations else 0.0,
            "target_rotation_deviation_deg": float(rotation_deviations[index]) if rotation_deviations else 0.0,
            "outlier_reasons": [],
        }
        if sample.reprojection_error_px is not None:
            item["reprojection_error_px"] = float(sample.reprojection_error_px)
        if translation_rms > 0.0 and item["target_translation_deviation_m"] > 2.0 * translation_rms:
            item["outlier_reasons"].append("target_translation_spread")
        if rotation_rms > 0.0 and item["target_rotation_deviation_deg"] > 2.0 * rotation_rms:
            item["outlier_reasons"].append("target_rotation_spread")
        if (
            sample.reprojection_error_px is not None
            and reprojection_rms > 0.0
            and float(sample.reprojection_error_px) > 2.0 * reprojection_rms
        ):
            item["outlier_reasons"].append("reprojection_error")
        report.append(item)
    return report


def target_pose_statistics(samples: Sequence[CalibrationSample], tool0_to_camera: Transform) -> dict[str, Any]:
    poses, mean_translation, translation_deviations, rotation_deviations = _target_pose_deviations(
        samples,
        tool0_to_camera,
    )
    if not poses:
        return {"sample_count": 0}
    reprojection_errors = [
        sample.reprojection_error_px
        for sample in samples
        if sample.reprojection_error_px is not None
    ]

    stats: dict[str, Any] = {
        "sample_count": len(poses),
        "target_translation_mean_m": [float(value) for value in mean_translation],
        "target_translation_rms_m": _rms(translation_deviations),
        "target_translation_max_m": max(translation_deviations),
        "target_rotation_rms_deg": _rms(rotation_deviations),
        "target_rotation_max_deg": max(rotation_deviations),
    }
    if reprojection_errors:
        stats["reprojection_error_mean_px"] = sum(reprojection_errors) / len(reprojection_errors)
        stats["reprojection_error_rms_px"] = _rms([float(value) for value in reprojection_errors])
        stats["reprojection_error_max_px"] = max(reprojection_errors)
    return stats


def _as_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping.")
    return value


def _parse_joint_positions(sample: dict[str, Any], root: dict[str, Any]) -> tuple[float, ...] | dict[str, float]:
    if "joint_positions_rad" not in sample:
        raise ValueError("sample must provide joint_positions_rad or T_base_tool0.")
    positions = sample["joint_positions_rad"]
    if isinstance(positions, dict):
        return {str(key): float(value) for key, value in positions.items()}

    joint_names = sample.get("joint_names", root.get("joint_names"))
    if joint_names:
        if len(joint_names) != len(positions):
            raise ValueError("joint_names length must match joint_positions_rad length.")
        return {str(name): float(value) for name, value in zip(joint_names, positions)}
    return tuple(float(value) for value in positions)


def _resolve_base_to_tool0(sample: dict[str, Any], root: dict[str, Any]) -> tuple[Transform, tuple[float, ...] | None]:
    for key in ("T_base_tool0", "base_to_tool0", "base_tool0"):
        if key in sample:
            return transform_from_mapping(_as_mapping(sample[key], key), field_name=key), None

    joint_positions = _parse_joint_positions(sample, root)
    transform = base_to_tool0_from_joints(joint_positions)
    if isinstance(joint_positions, dict):
        ordered = tuple(float(joint_positions[name]) for name in JOINT_NAMES)
    else:
        ordered = tuple(float(value) for value in joint_positions)
    return transform, ordered


def _camera_from_root_or_observation(observation: dict[str, Any], root: dict[str, Any]) -> CameraIntrinsics:
    for key in ("camera_intrinsics", "camera"):
        if key in observation:
            return parse_camera_intrinsics(_as_mapping(observation[key], key))
        if key in root:
            return parse_camera_intrinsics(_as_mapping(root[key], key))
    raise ValueError("target observation requires camera_intrinsics.")


def _optional_mapping(source: Mapping[str, Any], keys: Sequence[str]) -> dict[str, Any] | None:
    for key in keys:
        if key in source:
            return _as_mapping(source[key], key)
    return None


def _checkerboard_from_root_or_observation(
    observation: dict[str, Any],
    root: dict[str, Any],
    checkerboard_override: Mapping[str, Any] | None = None,
) -> CheckerboardSpec:
    spec = CheckerboardSpec.default()
    root_checkerboard = _optional_mapping(root, ("checkerboard", "board"))
    if root_checkerboard is not None:
        spec = CheckerboardSpec.from_mapping(root_checkerboard, base=spec)

    observation_checkerboard = _optional_mapping(observation, ("checkerboard", "board"))
    if observation_checkerboard is not None:
        spec = CheckerboardSpec.from_mapping(observation_checkerboard, base=spec)

    if checkerboard_override:
        spec = CheckerboardSpec.from_mapping(dict(checkerboard_override), base=spec)
    return spec


def _resolve_path(base_dir: Path, value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return base_dir / path


def _resolve_target_observation(
    sample: dict[str, Any],
    root: dict[str, Any],
    base_dir: Path,
    checkerboard_override: Mapping[str, Any] | None = None,
) -> tuple[Transform, float | None, str]:
    for key in ("T_camera_target", "camera_to_target", "target_in_camera"):
        if key in sample:
            return transform_from_mapping(_as_mapping(sample[key], key), field_name=key), None, "transform"

    observation = sample.get("target_observation", sample)
    observation = _as_mapping(observation, "target_observation")
    observation_type = str(observation.get("type", "")).lower().strip()
    if not observation_type and "image_path" in observation:
        observation_type = "checkerboard"
    if not observation_type and "translation_m" in observation:
        observation_type = "transform"

    if observation_type in {"transform", "pose", "target_in_camera"}:
        return transform_from_mapping(observation, field_name="target_observation"), None, "transform"

    if observation_type in {"checkerboard", "checkerboard_image"}:
        image_path = _resolve_path(base_dir, observation["image_path"])
        transform, reprojection_error_px, corner_count = estimate_checkerboard_pose(
            image_path,
            _checkerboard_from_root_or_observation(observation, root, checkerboard_override),
            _camera_from_root_or_observation(observation, root),
            solvepnp_flag=observation.get("solvepnp_flag"),
        )
        return transform, reprojection_error_px, f"checkerboard:{corner_count}_corners"

    if observation_type in {"pnp_points", "known_points", "circle_board", "circle_centers"}:
        object_points = observation["object_points_m"]
        image_points = observation["image_points_px"]
        if observation_type in {"circle_board", "circle_centers"} and len(object_points) < 4:
            raise ValueError(
                "RGB circle-board calibration input requires at least 4 known circle centers; "
                "3 centers are accepted only as a verification target."
            )
        transform, reprojection_error_px = estimate_pose_from_points(
            object_points,
            image_points,
            _camera_from_root_or_observation(observation, root),
            solvepnp_flag=observation.get("solvepnp_flag"),
        )
        return transform, reprojection_error_px, observation_type

    raise ValueError(f"unsupported target_observation.type: {observation_type!r}")


def resolve_samples_from_mapping(
    data: dict[str, Any],
    *,
    base_dir: str | Path = ".",
    checkerboard_override: Mapping[str, Any] | None = None,
) -> list[CalibrationSample]:
    root = _as_mapping(data, "sample YAML")
    raw_samples = root.get("samples")
    if not isinstance(raw_samples, list) or not raw_samples:
        raise ValueError("sample YAML must provide a non-empty samples list.")

    resolved = []
    for index, raw_sample in enumerate(raw_samples, start=1):
        sample = _as_mapping(raw_sample, f"samples[{index}]")
        sample_id = str(sample.get("id", f"sample_{index:02d}"))
        base_to_tool0, joints = _resolve_base_to_tool0(sample, root)
        camera_to_target, reprojection_error_px, target_source = _resolve_target_observation(
            sample,
            root,
            Path(base_dir),
            checkerboard_override,
        )
        resolved.append(
            CalibrationSample(
                sample_id=sample_id,
                base_to_tool0=base_to_tool0,
                camera_to_target=camera_to_target,
                joint_positions_rad=joints,
                reprojection_error_px=reprojection_error_px,
                target_source=target_source,
            )
        )
    return resolved


def load_samples(
    path: str | Path,
    *,
    checkerboard_override: Mapping[str, Any] | None = None,
) -> list[CalibrationSample]:
    sample_path = Path(path)
    return resolve_samples_from_mapping(
        read_yaml_file(sample_path),
        base_dir=sample_path.parent,
        checkerboard_override=checkerboard_override,
    )


def resolved_samples_to_dict(samples: Sequence[CalibrationSample]) -> dict[str, Any]:
    output: dict[str, Any] = {"samples": []}
    for sample in samples:
        item: dict[str, Any] = {
            "id": sample.sample_id,
            "T_base_tool0": sample.base_to_tool0.as_yaml_fields(),
            "T_camera_target": sample.camera_to_target.as_yaml_fields(),
            "target_source": sample.target_source,
        }
        if sample.joint_positions_rad is not None:
            item["joint_positions_rad"] = [float(value) for value in sample.joint_positions_rad]
        if sample.reprojection_error_px is not None:
            item["reprojection_error_px"] = float(sample.reprojection_error_px)
        output["samples"].append(item)
    return output
