from __future__ import annotations

import math

import numpy as np
import pytest

from object_detector.box_detector import (
    BoxDetection,
    yaw_to_marker_quaternion_xyzw,
    yaw_to_top_down_quaternion_xyzw,
)
from object_detector.image_assist import (
    CameraModel,
    ImageContourCandidate,
    ProjectionOverlap,
    detect_image_contours,
    detect_single_box_with_image_assist,
    fuse_detection_yaw,
    pnp_correct_detection,
)
from object_detector.transforms import Transform
from object_detector.vision_config import (
    BoxDetectorConfig,
    ExpectedBoxConfig,
    HsvMaskConfig,
    ImageAssistConfig,
    ImageAssistPnpCorrectionConfig,
    ImageAssistYawFusionConfig,
    PickZConfig,
    RoiConfig,
)


def _detector_config(**overrides) -> BoxDetectorConfig:
    values = {
        "pick_pose_topic": "/vision/pick_pose",
        "debug_markers_topic": "/vision/pick_debug_markers",
        "roi": RoiConfig(x_m=(-0.7, 0.7), y_m=(-0.7, 0.7), z_m=(0.0, 2.0)),
        "table_height_m": 0.0,
        "table_clearance_m": 0.01,
        "voxel_size_m": 0.002,
        "cluster_tolerance_m": 0.035,
        "min_cluster_points": 30,
        "max_cluster_points": 10000,
        "min_planar_confidence": 0.35,
        "gripper_yaw_offset_rad": 0.0,
        "tf_timeout_sec": 0.2,
        "pick_z": PickZConfig(top_offset_m=0.010, top_percentile=0.95, use_expected_box_top=True),
    }
    values.update(overrides)
    return BoxDetectorConfig(**values)


def _image_config(**overrides) -> ImageAssistConfig:
    values = {
        "enabled": True,
        "image_topic": "/camera/color/image_raw",
        "camera_info_topic": "/camera/color/camera_info",
        "max_image_age_sec": 0.5,
        "hsv_masks": (HsvMaskConfig(name="black_block", lower=(0, 0, 0), upper=(179, 255, 80)),),
        "min_contour_area_px": 40.0,
        "morph_kernel_px": 1,
        "yaw_fusion": ImageAssistYawFusionConfig(enabled=True, image_yaw_weight=0.8),
    }
    values.update(overrides)
    return ImageAssistConfig(**values)


def _detection(*, yaw_rad: float, confidence: float = 0.8, point_count: int = 100) -> BoxDetection:
    pick_yaw = yaw_rad + math.pi / 2.0
    return BoxDetection(
        center_m=(0.0, 0.0, 0.01),
        pick_position_m=(0.0, 0.0, 0.01),
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=pick_yaw,
        long_axis_yaw_rad=yaw_rad,
        confidence=confidence,
        point_count=point_count,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(pick_yaw),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(yaw_rad),
    )


def _expected_box_config(**overrides) -> ExpectedBoxConfig:
    values = {
        "length_m": 0.06,
        "width_m": 0.04,
        "height_m": 0.02,
        "planar_tolerance_m": 0.025,
        "min_observed_long_m": 0.035,
        "min_observed_short_m": 0.015,
        "use_known_height_for_pose": False,
    }
    values.update(overrides)
    return ExpectedBoxConfig(**values)


def _contour_candidate(*, image_score: float = 1.0) -> ImageContourCandidate:
    mask = np.ones((20, 20), dtype=np.uint8) * 255
    return ImageContourCandidate(
        mask=mask,
        points_px=np.asarray([[2.0, 2.0], [18.0, 2.0], [18.0, 10.0], [2.0, 10.0]], dtype=np.float64),
        center_px=(10.0, 6.0),
        long_axis_px=(1.0, 0.0),
        long_px=16.0,
        short_px=8.0,
        area_px=128.0,
        rectangularity=1.0,
        aspect_ratio=2.0,
        image_score=image_score,
    )


def _axis_delta_rad(a_rad: float, b_rad: float) -> float:
    return abs(0.5 * ((2.0 * (a_rad - b_rad) + math.pi) % (2.0 * math.pi) - math.pi))


def _project_box_top_corners(
    *,
    center_m: tuple[float, float, float],
    yaw_rad: float,
    expected_box: ExpectedBoxConfig,
    camera_model: CameraModel,
) -> np.ndarray:
    long_m = max(expected_box.length_m, expected_box.width_m)
    short_m = min(expected_box.length_m, expected_box.width_m)
    corners = np.asarray(
        [
            (-long_m * 0.5, -short_m * 0.5),
            (long_m * 0.5, -short_m * 0.5),
            (long_m * 0.5, short_m * 0.5),
            (-long_m * 0.5, short_m * 0.5),
        ],
        dtype=np.float64,
    )
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    rotation = np.asarray([[cos_yaw, -sin_yaw], [sin_yaw, cos_yaw]], dtype=np.float64)
    xy = corners @ rotation.T + np.asarray(center_m[:2], dtype=np.float64)
    z_m = center_m[2] + expected_box.height_m * 0.5
    return np.column_stack(
        (
            camera_model.fx * xy[:, 0] / z_m + camera_model.cx,
            camera_model.fy * xy[:, 1] / z_m + camera_model.cy,
        )
    )


def _top_surface_points(
    *,
    center_m: tuple[float, float, float],
    yaw_rad: float,
    length_m: float = 0.06,
    width_m: float = 0.04,
) -> np.ndarray:
    xs = np.linspace(-length_m * 0.5, length_m * 0.5, 20)
    ys = np.linspace(-width_m * 0.5, width_m * 0.5, 10)
    local_points = np.asarray([(x, y) for x in xs for y in ys], dtype=np.float64)
    cos_yaw = math.cos(yaw_rad)
    sin_yaw = math.sin(yaw_rad)
    rotation = np.asarray([[cos_yaw, -sin_yaw], [sin_yaw, cos_yaw]], dtype=np.float64)
    xy = local_points @ rotation.T + np.asarray(center_m[:2], dtype=np.float64)
    return np.column_stack((xy[:, 0], xy[:, 1], np.full(len(xy), center_m[2], dtype=np.float64)))


def _contour_from_projected_points(points_px: np.ndarray) -> ImageContourCandidate:
    center = np.mean(points_px, axis=0)
    edge_vectors = np.roll(points_px, -1, axis=0) - points_px
    edge_lengths = np.linalg.norm(edge_vectors, axis=1)
    long_index = int(np.argmax(edge_lengths))
    long_axis = edge_vectors[long_index] / max(float(edge_lengths[long_index]), 1e-9)
    long_px = float(np.max(edge_lengths))
    short_px = float(np.min(edge_lengths))
    return ImageContourCandidate(
        mask=np.ones((480, 640), dtype=np.uint8) * 255,
        points_px=points_px.astype(np.float64),
        center_px=(float(center[0]), float(center[1])),
        long_axis_px=(float(long_axis[0]), float(long_axis[1])),
        long_px=long_px,
        short_px=short_px,
        area_px=long_px * short_px,
        rectangularity=1.0,
        aspect_ratio=long_px / max(short_px, 1e-9),
        image_score=1.0,
    )


def test_detect_image_contours_finds_configured_black_block_mask():
    image = np.ones((120, 160, 3), dtype=np.uint8) * 255
    image[35:85, 55:105] = (0, 0, 0)

    mask, contours = detect_image_contours(image, _image_config())

    assert int(mask[60, 80]) == 255
    assert contours
    assert contours[0].area_px >= 2000
    assert contours[0].rectangularity > 0.9


def test_fuse_detection_yaw_uses_point_and_image_measurements_together():
    detection = _detection(yaw_rad=0.0, confidence=0.4, point_count=30)
    contour = _contour_candidate()
    overlap = ProjectionOverlap(inside_ratio=1.0, valid_count=30, inside_count=30)

    fused = fuse_detection_yaw(
        detection,
        math.radians(45.0),
        contour,
        overlap,
        _detector_config(),
        _image_config(),
    )

    assert fused.yaw_source == "pointcloud+image"
    assert _axis_delta_rad(fused.long_axis_yaw_rad, math.radians(45.0)) < math.radians(15.0)
    assert fused.yaw_confidence is not None
    assert fused.image_overlap == pytest.approx(1.0)


def test_yaw_disagreement_does_not_reject_detection_and_reports_low_confidence():
    detection = _detection(yaw_rad=0.0, confidence=1.0, point_count=120)
    contour = _contour_candidate()
    overlap = ProjectionOverlap(inside_ratio=1.0, valid_count=120, inside_count=120)

    fused = fuse_detection_yaw(
        detection,
        math.radians(90.0),
        contour,
        overlap,
        _detector_config(),
        _image_config(yaw_fusion=ImageAssistYawFusionConfig(enabled=True, image_yaw_weight=1.0)),
    )

    assert fused is not None
    assert fused.yaw_confidence is not None
    assert fused.yaw_confidence < 0.2


def test_pnp_correct_detection_replaces_xy_center_and_yaw_but_keeps_pick_z():
    camera_model = CameraModel(frame_id="camera", width=640, height=480, fx=500.0, fy=500.0, cx=320.0, cy=240.0)
    expected_box = _expected_box_config()
    detector_config = _detector_config(expected_box=expected_box)
    target_center = (0.020, -0.015, 0.600)
    target_yaw = math.radians(35.0)
    contour = _contour_from_projected_points(
        _project_box_top_corners(
            center_m=target_center,
            yaw_rad=target_yaw,
            expected_box=expected_box,
            camera_model=camera_model,
        )
    )
    detection = BoxDetection(
        center_m=(0.0, 0.0, 0.600),
        pick_position_m=(0.0, 0.0, 0.590),
        dimensions_m=(0.06, 0.04, 0.02),
        yaw_rad=math.pi / 2.0,
        long_axis_yaw_rad=0.0,
        confidence=0.8,
        point_count=120,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(math.pi / 2.0),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(0.0),
    )

    corrected = pnp_correct_detection(
        detection,
        contour,
        ProjectionOverlap(inside_ratio=1.0, valid_count=120, inside_count=120),
        camera_model,
        Transform.identity(),
        detector_config,
        _image_config(),
    )

    assert corrected.yaw_source == "pointcloud+image+pnp"
    assert corrected.center_m[:2] == pytest.approx(target_center[:2], abs=0.002)
    assert corrected.center_m[2] == pytest.approx(detection.center_m[2])
    assert corrected.pick_position_m[:2] == pytest.approx(target_center[:2], abs=0.002)
    assert corrected.pick_position_m[2] == pytest.approx(detection.pick_position_m[2])
    assert _axis_delta_rad(corrected.long_axis_yaw_rad, target_yaw) < math.radians(2.0)


def test_detect_single_box_with_image_assist_falls_back_without_image_inputs():
    points = np.asarray(
        [(x, y, 1.0) for x in np.linspace(-0.03, 0.03, 20) for y in np.linspace(-0.02, 0.02, 10)],
        dtype=np.float64,
    )

    result = detect_single_box_with_image_assist(
        points,
        _detector_config(),
        _image_config(),
        image_bgr=None,
        camera_model=None,
        base_to_camera=Transform.identity(),
    )

    assert result.detection is not None
    assert result.image_assist_state == "image_unavailable"


def test_detect_single_box_with_image_assist_applies_pnp_to_published_candidates():
    import cv2  # type: ignore

    camera_model = CameraModel(frame_id="camera", width=640, height=480, fx=500.0, fy=500.0, cx=320.0, cy=240.0)
    expected_box = _expected_box_config()
    target_center = (0.005, -0.004, 0.600)
    target_yaw = math.radians(20.0)
    image = np.ones((480, 640, 3), dtype=np.uint8) * 255
    contour_px = _project_box_top_corners(
        center_m=target_center,
        yaw_rad=target_yaw,
        expected_box=expected_box,
        camera_model=camera_model,
    )
    cv2.fillConvexPoly(image, np.rint(contour_px).astype(np.int32), (0, 0, 0))

    result = detect_single_box_with_image_assist(
        _top_surface_points(center_m=(0.0, 0.0, 0.600), yaw_rad=0.0),
        _detector_config(
            pick_z=PickZConfig(top_offset_m=0.010, top_percentile=0.95, use_expected_box_top=False),
            expected_box=expected_box,
        ),
        _image_config(),
        image_bgr=image,
        camera_model=camera_model,
        base_to_camera=Transform.identity(),
    )

    assert result.reason == "ok"
    assert result.image_assist_state.startswith("pnp_")
    assert result.detection is not None
    assert result.detection.yaw_source == "pointcloud+image+pnp"
    assert result.candidates
    assert result.candidates[0].yaw_source == "pointcloud+image+pnp"
    assert result.candidates[0].center_m[:2] == pytest.approx(target_center[:2], abs=0.004)
    assert result.candidates[0].center_m[2] == pytest.approx(0.600)
    assert _axis_delta_rad(result.candidates[0].long_axis_yaw_rad, target_yaw) < math.radians(3.0)


def test_image_assist_analyzes_each_contour_separately_when_points_merge():
    points = []
    for center_x in (-0.035, 0.035):
        for x in np.linspace(center_x - 0.028, center_x + 0.028, 18):
            for y in np.linspace(-0.012, 0.012, 10):
                points.append((x, y, 0.0205))
    points = np.asarray(points, dtype=np.float64)
    image = np.ones((320, 640, 3), dtype=np.uint8) * 255
    image[190:260, 145:315] = (0, 0, 0)
    image[190:260, 325:505] = (0, 0, 0)
    camera_model = type(
        "CameraModel",
        (),
        {
            "frame_id": "base_link",
            "width": 640,
            "height": 320,
            "fx": 50.0,
            "fy": 50.0,
            "cx": 320.0,
            "cy": 225.0,
        },
    )()
    detector_config = _detector_config(
        pick_z=PickZConfig(top_offset_m=0.010, top_percentile=0.95, use_expected_box_top=False),
        expected_box=ExpectedBoxConfig(
            length_m=0.06,
            width_m=0.04,
            height_m=0.02,
            planar_tolerance_m=0.025,
            min_observed_long_m=0.035,
            min_observed_short_m=0.015,
            use_known_height_for_pose=True,
        ),
    )

    result = detect_single_box_with_image_assist(
        points,
        detector_config,
        _image_config(pnp_correction=ImageAssistPnpCorrectionConfig(enabled=False)),
        image_bgr=image,
        camera_model=camera_model,
        base_to_camera=Transform.identity(),
    )

    assert result.reason == "ok"
    assert result.candidate_count == 2
    centers_x = sorted(detection.center_m[0] for detection in result.candidates)
    assert centers_x == pytest.approx([-0.035, 0.035], abs=0.006)
