from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from object_detector.calibration_io import read_yaml_file
from object_detector.ur5_kinematics import (
    JOINT_NAMES,
    ordered_joint_positions,
    ordered_joint_positions_from_names,
)


@dataclass(frozen=True)
class ScanPoseConfig:
    name: str
    joint_names: tuple[str, ...]
    joint_positions_rad: tuple[float, ...]
    status: str = "requires_physical_validation"


@dataclass(frozen=True)
class RoiConfig:
    x_m: tuple[float, float]
    y_m: tuple[float, float]
    z_m: tuple[float, float]


@dataclass(frozen=True)
class PartialVisibilityConfig:
    enabled: bool
    min_cluster_points: int
    min_observed_long_m: float
    min_observed_short_m: float
    min_planar_confidence: float


@dataclass(frozen=True)
class ExpectedBoxConfig:
    length_m: float
    width_m: float
    height_m: float
    planar_tolerance_m: float
    min_observed_long_m: float
    min_observed_short_m: float
    use_known_height_for_pose: bool
    partial_visibility: PartialVisibilityConfig | None = None


@dataclass(frozen=True)
class PickZConfig:
    top_offset_m: float
    top_percentile: float
    use_expected_box_top: bool
    support_heights_m: tuple[float, ...] = ()
    support_snap_tolerance_m: float = 0.006


@dataclass(frozen=True)
class YawSmoothingConfig:
    enabled: bool
    deadband_rad: float
    ema_alpha: float


@dataclass(frozen=True)
class StaticPoseRefinementConfig:
    enabled: bool
    position_tolerance_m: float
    yaw_tolerance_rad: float
    ema_alpha: float
    min_ema_alpha: float = 0.02
    ema_alpha_decay_rate: float = 0.85


@dataclass(frozen=True)
class StaticPoseConfig:
    enabled: bool
    settle_window_sec: float
    settle_min_detections: int
    settle_position_tolerance_m: float
    settle_yaw_tolerance_rad: float
    position_tolerance_m: float
    yaw_tolerance_rad: float
    refinement: StaticPoseRefinementConfig | None = None


@dataclass(frozen=True)
class TemporalFilterConfig:
    enabled: bool
    window_sec: float
    min_detections: int
    max_position_jump_m: float
    hold_last_sec: float
    yaw_smoothing: YawSmoothingConfig | None = None
    static_pose: StaticPoseConfig | None = None


@dataclass(frozen=True)
class SelectionConfig:
    max_tracking_distance_m: float = 0.06
    lost_timeout_sec: float = 1.0


@dataclass(frozen=True)
class HsvMaskConfig:
    name: str
    lower: tuple[int, int, int]
    upper: tuple[int, int, int]


@dataclass(frozen=True)
class ImageAssistYawFusionConfig:
    enabled: bool
    image_yaw_weight: float


@dataclass(frozen=True)
class ImageAssistPnpCorrectionConfig:
    enabled: bool = True
    center_axes: str = "xy"
    replacement_policy: str = "aggressive"
    iterations_count: int = 100
    ransac_reprojection_error_px: float = 8.0
    confidence: float = 0.99
    min_inliers: int = 4


@dataclass(frozen=True)
class ImageAssistConfig:
    enabled: bool
    image_topic: str
    camera_info_topic: str
    max_image_age_sec: float
    hsv_masks: tuple[HsvMaskConfig, ...]
    min_contour_area_px: float
    morph_kernel_px: int
    yaw_fusion: ImageAssistYawFusionConfig
    pnp_correction: ImageAssistPnpCorrectionConfig = field(default_factory=ImageAssistPnpCorrectionConfig)


@dataclass(frozen=True)
class BoxDetectorConfig:
    pick_pose_topic: str
    debug_markers_topic: str
    roi: RoiConfig
    table_height_m: float
    table_clearance_m: float
    voxel_size_m: float
    cluster_tolerance_m: float
    min_cluster_points: int
    max_cluster_points: int
    min_planar_confidence: float
    gripper_yaw_offset_rad: float
    tf_timeout_sec: float
    pick_z: PickZConfig
    expected_box: ExpectedBoxConfig | None = None
    temporal_filter: TemporalFilterConfig | None = None
    pick_poses_topic: str = "/vision/pick_poses"
    max_pick_pose_candidates: int = 10
    selection: SelectionConfig = field(default_factory=SelectionConfig)


@dataclass(frozen=True)
class VisionPickingConfig:
    base_frame: str
    tool_frame: str
    camera_frame: str
    pointcloud_topic: str
    scan_pose: ScanPoseConfig
    detector: BoxDetectorConfig
    image_assist: ImageAssistConfig | None = None


def _root_mapping(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("vision picking YAML must contain a mapping.")
    root = data.get("vision_picking", data)
    if not isinstance(root, dict):
        raise ValueError("vision_picking must be a mapping.")
    return root


def _non_empty_string(data: dict[str, Any], key: str, default: str) -> str:
    value = str(data.get(key, default)).strip()
    if not value:
        raise ValueError(f"{key} must not be empty.")
    return value


def _number(data: dict[str, Any], key: str, default: float) -> float:
    value = float(data.get(key, default))
    if value != value:
        raise ValueError(f"{key} must not be NaN.")
    return value


def _positive_number(data: dict[str, Any], key: str, default: float) -> float:
    value = _number(data, key, default)
    if value <= 0.0:
        raise ValueError(f"{key} must be positive.")
    return value


def _non_negative_number(data: dict[str, Any], key: str, default: float) -> float:
    value = _number(data, key, default)
    if value < 0.0:
        raise ValueError(f"{key} must be non-negative.")
    return value


def _bool(data: dict[str, Any], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    raise ValueError(f"{key} must be a boolean.")


def _positive_int(data: dict[str, Any], key: str, default: int) -> int:
    value = int(data.get(key, default))
    if value <= 0:
        raise ValueError(f"{key} must be positive.")
    return value


def _range_pair(data: dict[str, Any], key: str, default: tuple[float, float]) -> tuple[float, float]:
    raw_value = data.get(key, default)
    if not isinstance(raw_value, (list, tuple)) or len(raw_value) != 2:
        raise ValueError(f"{key} must contain exactly two numeric values.")
    result = (float(raw_value[0]), float(raw_value[1]))
    if result[0] >= result[1]:
        raise ValueError(f"{key} min must be smaller than max.")
    return result


def _non_negative_number_sequence(
    data: dict[str, Any],
    key: str,
    default: tuple[float, ...],
) -> tuple[float, ...]:
    raw_value = data.get(key, default)
    if raw_value is None:
        raw_value = ()
    if not isinstance(raw_value, (list, tuple)):
        raise ValueError(f"{key} must contain a list of non-negative numeric values.")
    result = tuple(float(value) for value in raw_value)
    if any(value < 0.0 or value != value for value in result):
        raise ValueError(f"{key} values must be non-negative numbers.")
    return result


def _int_triplet(raw_value: Any, key: str) -> tuple[int, int, int]:
    if not isinstance(raw_value, (list, tuple)) or len(raw_value) != 3:
        raise ValueError(f"{key} must contain exactly three HSV integer values.")
    result = tuple(int(value) for value in raw_value)
    if any(value < 0 for value in result):
        raise ValueError(f"{key} values must be non-negative.")
    if result[0] > 179 or result[1] > 255 or result[2] > 255:
        raise ValueError(f"{key} must be within OpenCV HSV ranges [179, 255, 255].")
    return result  # type: ignore[return-value]


def _parse_roi_config(data: Any) -> RoiConfig:
    if data is None:
        raw_roi: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw_roi = data
    else:
        raise ValueError("detector.roi must be a mapping.")
    return RoiConfig(
        x_m=_range_pair(raw_roi, "x_m", (-0.7, 0.7)),
        y_m=_range_pair(raw_roi, "y_m", (-0.7, 0.7)),
        z_m=_range_pair(raw_roi, "z_m", (0.0, 1.2)),
    )


def _parse_expected_box_config(data: Any) -> ExpectedBoxConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("detector.expected_box must be a mapping.")

    length_m = _positive_number(data, "length_m", 0.06)
    width_m = _positive_number(data, "width_m", 0.04)
    height_m = _positive_number(data, "height_m", 0.02)
    planar_tolerance_m = _non_negative_number(data, "planar_tolerance_m", 0.025)
    expected_long_m = max(length_m, width_m)
    expected_short_m = min(length_m, width_m)
    min_observed_long_m = _positive_number(
        data,
        "min_observed_long_m",
        max(expected_long_m - planar_tolerance_m, 1e-6),
    )
    min_observed_short_m = _positive_number(
        data,
        "min_observed_short_m",
        max(expected_short_m - planar_tolerance_m, 1e-6),
    )
    if min_observed_short_m > min_observed_long_m:
        raise ValueError("detector.expected_box min observed short must be <= long.")

    return ExpectedBoxConfig(
        length_m=length_m,
        width_m=width_m,
        height_m=height_m,
        planar_tolerance_m=planar_tolerance_m,
        min_observed_long_m=min_observed_long_m,
        min_observed_short_m=min_observed_short_m,
        use_known_height_for_pose=_bool(data, "use_known_height_for_pose", True),
        partial_visibility=_parse_partial_visibility_config(
            data.get("partial_visibility"),
            expected_long_m=expected_long_m,
            expected_short_m=expected_short_m,
        ),
    )


def _parse_pick_z_config(data: Any) -> PickZConfig:
    if data is None:
        raw: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw = data
    else:
        raise ValueError("detector.pick_z must be a mapping.")

    top_percentile = _number(raw, "top_percentile", 0.95)
    if not 0.0 <= top_percentile <= 1.0:
        raise ValueError("detector.pick_z.top_percentile must be between 0.0 and 1.0.")

    return PickZConfig(
        top_offset_m=_non_negative_number(raw, "top_offset_m", 0.010),
        top_percentile=top_percentile,
        use_expected_box_top=_bool(raw, "use_expected_box_top", True),
        support_heights_m=_non_negative_number_sequence(raw, "support_heights_m", ()),
        support_snap_tolerance_m=_non_negative_number(raw, "support_snap_tolerance_m", 0.006),
    )


def _parse_partial_visibility_config(
    data: Any,
    *,
    expected_long_m: float,
    expected_short_m: float,
) -> PartialVisibilityConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("detector.expected_box.partial_visibility must be a mapping.")

    enabled = _bool(data, "enabled", True)
    if not enabled:
        return PartialVisibilityConfig(
            enabled=False,
            min_cluster_points=1,
            min_observed_long_m=expected_long_m,
            min_observed_short_m=expected_short_m,
            min_planar_confidence=1.0,
        )

    min_planar_confidence = _number(data, "min_planar_confidence", 0.2)
    if not 0.0 <= min_planar_confidence <= 1.0:
        raise ValueError("detector.expected_box.partial_visibility.min_planar_confidence must be between 0.0 and 1.0.")

    min_observed_long_m = _positive_number(
        data,
        "min_observed_long_m",
        max(expected_long_m * 0.45, 1e-6),
    )
    min_observed_short_m = _positive_number(
        data,
        "min_observed_short_m",
        max(expected_short_m * 0.25, 1e-6),
    )
    if min_observed_short_m > min_observed_long_m:
        raise ValueError("detector.expected_box.partial_visibility min observed short must be <= long.")

    return PartialVisibilityConfig(
        enabled=True,
        min_cluster_points=_positive_int(data, "min_cluster_points", 15),
        min_observed_long_m=min_observed_long_m,
        min_observed_short_m=min_observed_short_m,
        min_planar_confidence=min_planar_confidence,
    )


def _parse_yaw_smoothing_config(data: Any) -> YawSmoothingConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("detector.temporal_filter.yaw_smoothing must be a mapping.")

    enabled = _bool(data, "enabled", True)
    if not enabled:
        return YawSmoothingConfig(enabled=False, deadband_rad=0.0, ema_alpha=1.0)

    ema_alpha = _number(data, "ema_alpha", 0.25)
    if not 0.0 < ema_alpha <= 1.0:
        raise ValueError("detector.temporal_filter.yaw_smoothing.ema_alpha must be > 0.0 and <= 1.0.")

    return YawSmoothingConfig(
        enabled=True,
        deadband_rad=_non_negative_number(data, "deadband_rad", 0.05236),
        ema_alpha=ema_alpha,
    )


def _parse_static_pose_refinement_config(data: Any) -> StaticPoseRefinementConfig | None:
    if data is None:
        return StaticPoseRefinementConfig(
            enabled=True,
            position_tolerance_m=0.003,
            yaw_tolerance_rad=0.03491,
            ema_alpha=0.1,
            min_ema_alpha=0.02,
            ema_alpha_decay_rate=0.85,
        )
    if not isinstance(data, dict):
        raise ValueError("detector.temporal_filter.static_pose.refinement must be a mapping.")

    enabled = _bool(data, "enabled", True)
    ema_alpha = _number(data, "ema_alpha", 0.1)
    if not 0.0 < ema_alpha <= 1.0:
        raise ValueError("detector.temporal_filter.static_pose.refinement.ema_alpha must be > 0.0 and <= 1.0.")
    min_ema_alpha = _number(data, "min_ema_alpha", 0.02)
    if not 0.0 < min_ema_alpha <= ema_alpha:
        raise ValueError(
            "detector.temporal_filter.static_pose.refinement.min_ema_alpha must be > 0.0 and <= ema_alpha."
        )
    ema_alpha_decay_rate = _number(data, "ema_alpha_decay_rate", 0.85)
    if not 0.0 < ema_alpha_decay_rate <= 1.0:
        raise ValueError(
            "detector.temporal_filter.static_pose.refinement.ema_alpha_decay_rate must be > 0.0 and <= 1.0."
        )
    return StaticPoseRefinementConfig(
        enabled=enabled,
        position_tolerance_m=_non_negative_number(data, "position_tolerance_m", 0.003),
        yaw_tolerance_rad=_non_negative_number(data, "yaw_tolerance_rad", 0.03491),
        ema_alpha=ema_alpha,
        min_ema_alpha=min_ema_alpha,
        ema_alpha_decay_rate=ema_alpha_decay_rate,
    )


def _parse_static_pose_config(data: Any) -> StaticPoseConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("detector.temporal_filter.static_pose must be a mapping.")

    enabled = _bool(data, "enabled", False)
    if not enabled:
        return StaticPoseConfig(
            enabled=False,
            settle_window_sec=0.0,
            settle_min_detections=1,
            settle_position_tolerance_m=0.0,
            settle_yaw_tolerance_rad=0.0,
            position_tolerance_m=0.0,
            yaw_tolerance_rad=0.0,
            refinement=_parse_static_pose_refinement_config(data.get("refinement")),
        )

    return StaticPoseConfig(
        enabled=True,
        settle_window_sec=_positive_number(data, "settle_window_sec", 0.5),
        settle_min_detections=_positive_int(data, "settle_min_detections", 3),
        settle_position_tolerance_m=_non_negative_number(data, "settle_position_tolerance_m", 0.010),
        settle_yaw_tolerance_rad=_non_negative_number(data, "settle_yaw_tolerance_rad", 0.17453),
        position_tolerance_m=_non_negative_number(data, "position_tolerance_m", 0.015),
        yaw_tolerance_rad=_non_negative_number(data, "yaw_tolerance_rad", 0.17453),
        refinement=_parse_static_pose_refinement_config(data.get("refinement")),
    )


def _parse_temporal_filter_config(data: Any) -> TemporalFilterConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("detector.temporal_filter must be a mapping.")
    enabled = _bool(data, "enabled", True)
    if not enabled:
        return TemporalFilterConfig(
            enabled=False,
            window_sec=0.0,
            min_detections=1,
            max_position_jump_m=0.0,
            hold_last_sec=0.0,
            yaw_smoothing=_parse_yaw_smoothing_config(data.get("yaw_smoothing")),
            static_pose=_parse_static_pose_config(data.get("static_pose")),
        )
    return TemporalFilterConfig(
        enabled=True,
        window_sec=_positive_number(data, "window_sec", 2.0),
        min_detections=_positive_int(data, "min_detections", 3),
        max_position_jump_m=_positive_number(data, "max_position_jump_m", 0.03),
        hold_last_sec=_non_negative_number(data, "hold_last_sec", 1.0),
        yaw_smoothing=_parse_yaw_smoothing_config(data.get("yaw_smoothing")),
        static_pose=_parse_static_pose_config(data.get("static_pose")),
    )


def _parse_selection_config(data: Any) -> SelectionConfig:
    if data is None:
        raw: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw = data
    else:
        raise ValueError("detector.selection must be a mapping.")
    return SelectionConfig(
        max_tracking_distance_m=_positive_number(raw, "max_tracking_distance_m", 0.06),
        lost_timeout_sec=_positive_number(raw, "lost_timeout_sec", 1.0),
    )


def _parse_hsv_masks(data: Any) -> tuple[HsvMaskConfig, ...]:
    if data is None:
        return (
            HsvMaskConfig(
                name="black_block",
                lower=(0, 0, 0),
                upper=(179, 255, 80),
            ),
        )
    if not isinstance(data, (list, tuple)):
        raise ValueError("image_assist.hsv_masks must be a list.")
    masks: list[HsvMaskConfig] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"image_assist.hsv_masks[{index}] must be a mapping.")
        name = _non_empty_string(item, "name", f"mask_{index + 1}")
        lower = _int_triplet(item.get("lower"), f"image_assist.hsv_masks[{index}].lower")
        upper = _int_triplet(item.get("upper"), f"image_assist.hsv_masks[{index}].upper")
        masks.append(HsvMaskConfig(name=name, lower=lower, upper=upper))
    if not masks:
        raise ValueError("image_assist.hsv_masks must contain at least one mask.")
    return tuple(masks)


def _parse_image_assist_yaw_fusion_config(data: Any) -> ImageAssistYawFusionConfig:
    if data is None:
        raw: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw = data
    else:
        raise ValueError("image_assist.yaw_fusion must be a mapping.")

    enabled = _bool(raw, "enabled", True)
    if not enabled:
        return ImageAssistYawFusionConfig(enabled=False, image_yaw_weight=0.0)

    image_yaw_weight = _non_negative_number(raw, "image_yaw_weight", 0.8)
    return ImageAssistYawFusionConfig(enabled=True, image_yaw_weight=image_yaw_weight)


def _parse_image_assist_pnp_correction_config(data: Any) -> ImageAssistPnpCorrectionConfig:
    if data is None:
        raw: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw = data
    else:
        raise ValueError("image_assist.pnp_correction must be a mapping.")

    enabled = _bool(raw, "enabled", True)
    center_axes = _non_empty_string(raw, "center_axes", "xy")
    if center_axes != "xy":
        raise ValueError("image_assist.pnp_correction.center_axes must be 'xy'.")

    replacement_policy = _non_empty_string(raw, "replacement_policy", "aggressive")
    if replacement_policy != "aggressive":
        raise ValueError("image_assist.pnp_correction.replacement_policy must be 'aggressive'.")

    confidence = _number(raw, "confidence", 0.99)
    if not 0.0 < confidence <= 1.0:
        raise ValueError("image_assist.pnp_correction.confidence must be > 0.0 and <= 1.0.")

    min_inliers = _positive_int(raw, "min_inliers", 4)
    if min_inliers > 4:
        raise ValueError("image_assist.pnp_correction.min_inliers must be <= 4.")

    return ImageAssistPnpCorrectionConfig(
        enabled=enabled,
        center_axes=center_axes,
        replacement_policy=replacement_policy,
        iterations_count=_positive_int(raw, "iterations_count", 100),
        ransac_reprojection_error_px=_positive_number(raw, "ransac_reprojection_error_px", 8.0),
        confidence=confidence,
        min_inliers=min_inliers,
    )


def _parse_image_assist_config(data: Any) -> ImageAssistConfig | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("image_assist must be a mapping.")

    enabled = _bool(data, "enabled", False)
    return ImageAssistConfig(
        enabled=enabled,
        image_topic=_non_empty_string(data, "image_topic", "/camera/color/image_raw"),
        camera_info_topic=_non_empty_string(data, "camera_info_topic", "/camera/color/camera_info"),
        max_image_age_sec=_positive_number(data, "max_image_age_sec", 0.5),
        hsv_masks=_parse_hsv_masks(data.get("hsv_masks")),
        min_contour_area_px=_positive_number(data, "min_contour_area_px", 80.0),
        morph_kernel_px=_positive_int(data, "morph_kernel_px", 5),
        yaw_fusion=_parse_image_assist_yaw_fusion_config(data.get("yaw_fusion")),
        pnp_correction=_parse_image_assist_pnp_correction_config(data.get("pnp_correction")),
    )


def _parse_detector_config(data: Any) -> BoxDetectorConfig:
    if data is None:
        raw_detector: dict[str, Any] = {}
    elif isinstance(data, dict):
        raw_detector = data
    else:
        raise ValueError("detector must be a mapping.")

    min_cluster_points = _positive_int(raw_detector, "min_cluster_points", 200)
    max_cluster_points = _positive_int(raw_detector, "max_cluster_points", 20000)
    if min_cluster_points > max_cluster_points:
        raise ValueError("detector.min_cluster_points must be <= max_cluster_points.")

    min_planar_confidence = _number(raw_detector, "min_planar_confidence", 0.35)
    if not 0.0 <= min_planar_confidence <= 1.0:
        raise ValueError("detector.min_planar_confidence must be between 0.0 and 1.0.")

    return BoxDetectorConfig(
        pick_pose_topic=_non_empty_string(raw_detector, "pick_pose_topic", "/vision/pick_pose"),
        debug_markers_topic=_non_empty_string(
            raw_detector,
            "debug_markers_topic",
            "/vision/pick_debug_markers",
        ),
        roi=_parse_roi_config(raw_detector.get("roi")),
        table_height_m=_number(raw_detector, "table_height_m", 0.0),
        table_clearance_m=_non_negative_number(raw_detector, "table_clearance_m", 0.015),
        voxel_size_m=_positive_number(raw_detector, "voxel_size_m", 0.005),
        cluster_tolerance_m=_positive_number(raw_detector, "cluster_tolerance_m", 0.03),
        min_cluster_points=min_cluster_points,
        max_cluster_points=max_cluster_points,
        min_planar_confidence=min_planar_confidence,
        gripper_yaw_offset_rad=_number(raw_detector, "gripper_yaw_offset_rad", 0.0),
        tf_timeout_sec=_positive_number(raw_detector, "tf_timeout_sec", 0.2),
        pick_z=_parse_pick_z_config(raw_detector.get("pick_z")),
        expected_box=_parse_expected_box_config(raw_detector.get("expected_box")),
        temporal_filter=_parse_temporal_filter_config(raw_detector.get("temporal_filter")),
        pick_poses_topic=_non_empty_string(raw_detector, "pick_poses_topic", "/vision/pick_poses"),
        max_pick_pose_candidates=_positive_int(raw_detector, "max_pick_pose_candidates", 10),
        selection=_parse_selection_config(raw_detector.get("selection")),
    )


def parse_vision_picking_config(data: Any) -> VisionPickingConfig:
    root = _root_mapping(data)
    raw_scan_pose = root.get("scan_pose", {})
    if not isinstance(raw_scan_pose, dict):
        raise ValueError("scan_pose must be a mapping.")

    raw_joint_names = raw_scan_pose.get("joint_names", JOINT_NAMES)
    joint_names = tuple(str(name).strip() for name in raw_joint_names)
    if len(joint_names) != len(JOINT_NAMES) or any(not name for name in joint_names):
        raise ValueError("scan_pose.joint_names must contain exactly 6 non-empty UR5 joint names.")

    if "joint_positions_rad" not in raw_scan_pose:
        raise ValueError("scan_pose.joint_positions_rad must be set.")
    raw_joint_positions = raw_scan_pose["joint_positions_rad"]
    if isinstance(raw_joint_positions, dict):
        joint_positions = ordered_joint_positions(raw_joint_positions)
    else:
        joint_positions = ordered_joint_positions_from_names(joint_names, raw_joint_positions)

    scan_pose = ScanPoseConfig(
        name=_non_empty_string(raw_scan_pose, "name", "PICK_READY"),
        joint_names=joint_names,
        joint_positions_rad=joint_positions,
        status=_non_empty_string(raw_scan_pose, "status", "requires_physical_validation"),
    )
    return VisionPickingConfig(
        base_frame=_non_empty_string(root, "base_frame", "base_link"),
        tool_frame=_non_empty_string(root, "tool_frame", "tool0"),
        camera_frame=_non_empty_string(root, "camera_frame", "camera_color_optical_frame"),
        pointcloud_topic=_non_empty_string(root, "pointcloud_topic", "/camera/depth/color/points"),
        scan_pose=scan_pose,
        detector=_parse_detector_config(root.get("detector")),
        image_assist=_parse_image_assist_config(root.get("image_assist")),
    )


def load_vision_picking_config(path: str | Path) -> VisionPickingConfig:
    return parse_vision_picking_config(read_yaml_file(path))


def with_image_assist_pnp_correction_enabled(
    config: VisionPickingConfig,
    enabled: bool | None,
) -> VisionPickingConfig:
    if enabled is None or config.image_assist is None:
        return config
    image_assist = config.image_assist
    pnp_correction = image_assist.pnp_correction
    if pnp_correction.enabled == enabled:
        return config
    return replace(
        config,
        image_assist=replace(
            image_assist,
            pnp_correction=replace(pnp_correction, enabled=enabled),
        ),
    )
