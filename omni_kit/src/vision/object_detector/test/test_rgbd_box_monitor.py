from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from object_detector.box_detector import BoxDetection, yaw_to_marker_quaternion_xyzw, yaw_to_top_down_quaternion_xyzw
from object_detector.rgbd_box_monitor import (
    CameraModel,
    ClickTarget,
    best_pick_pose_msgs_by_label,
    bgr_image_msg_payload,
    box_axis_endpoints_base,
    dashed_line_segments,
    grid_cell_labels,
    label_at_image_point,
    grid_line_positions,
    marker_box_axis_endpoints_frame,
    marker_box_corners_frame,
    marker_box_footprint_corners_frame,
    marker_box_snapshot_from_markers,
    marker_box_yaw_rad,
    normalize_grid_divisions,
    oriented_box_corners_base,
    oriented_box_footprint_corners_base,
    project_camera_points,
    projected_bbox_px,
)


def _marker_array(*markers):
    return SimpleNamespace(markers=list(markers))


def _cube_marker(
    *,
    frame_id: str = "base_link",
    namespace: str = "rgbd_box_detector",
    action: int = 0,
):
    return SimpleNamespace(
        header=SimpleNamespace(frame_id=frame_id),
        ns=namespace,
        type=1,
        action=action,
        pose=SimpleNamespace(
            position=SimpleNamespace(x=0.1, y=0.2, z=0.3),
            orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
        ),
        scale=SimpleNamespace(x=0.06, y=0.04, z=0.02),
    )


def _pick_pose_msg(
    *,
    label: str = "",
    rank: int = 0,
    confidence: float = 0.0,
    point_count: int = 0,
    selected: bool = False,
):
    return SimpleNamespace(
        label=label,
        rank=rank,
        confidence=confidence,
        point_count=point_count,
        selected=selected,
    )


def test_oriented_box_projection_produces_visible_bbox():
    detection = BoxDetection(
        center_m=(0.0, 0.0, 1.0),
        pick_position_m=(0.0, 0.0, 1.0),
        dimensions_m=(0.2, 0.1, 0.1),
        yaw_rad=math.pi / 2.0,
        long_axis_yaw_rad=0.0,
        confidence=0.9,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(math.pi / 2.0),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(0.0),
    )
    camera_model = CameraModel(
        frame_id="camera_color_optical_frame",
        width=200,
        height=120,
        fx=100.0,
        fy=100.0,
        cx=100.0,
        cy=60.0,
    )

    corners_camera = oriented_box_corners_base(detection)
    pixels, valid = project_camera_points(corners_camera, camera_model)
    bbox = projected_bbox_px(pixels, valid, camera_model.width, camera_model.height)

    assert valid.all()
    assert bbox is not None
    assert bbox[0] < 100 < bbox[2]
    assert bbox[1] < 60 < bbox[3]


def test_oriented_box_footprint_uses_center_plane_only():
    detection = BoxDetection(
        center_m=(1.0, 2.0, 3.0),
        pick_position_m=(1.0, 2.0, 3.0),
        dimensions_m=(0.2, 0.1, 0.1),
        yaw_rad=math.pi / 2.0,
        long_axis_yaw_rad=0.0,
        confidence=0.9,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(math.pi / 2.0),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(0.0),
    )

    corners = oriented_box_footprint_corners_base(detection)

    assert corners == pytest.approx(
        np.asarray(
            [
                [0.9, 1.95, 3.0],
                [1.1, 1.95, 3.0],
                [1.1, 2.05, 3.0],
                [0.9, 2.05, 3.0],
            ],
            dtype=np.float64,
        )
    )


def test_box_axis_endpoints_follow_yaw_and_z_up():
    detection = BoxDetection(
        center_m=(1.0, 2.0, 3.0),
        pick_position_m=(1.0, 2.0, 3.0),
        dimensions_m=(0.2, 0.1, 0.1),
        yaw_rad=math.pi,
        long_axis_yaw_rad=math.pi / 2.0,
        confidence=0.9,
        point_count=100,
        pose_rotation_xyzw=yaw_to_top_down_quaternion_xyzw(math.pi),
        marker_rotation_xyzw=yaw_to_marker_quaternion_xyzw(math.pi / 2.0),
    )

    axes = box_axis_endpoints_base(detection)

    assert axes[0] == pytest.approx((1.0, 2.0, 3.0))
    assert axes[1] == pytest.approx((1.0, 2.13, 3.0))
    assert axes[2] == pytest.approx((0.87, 2.0, 3.0))
    assert axes[3] == pytest.approx((1.0, 2.0, 3.13))


def test_marker_box_snapshot_reads_detector_cube_marker():
    snapshot = marker_box_snapshot_from_markers(_marker_array(_cube_marker()))

    assert snapshot is not None
    assert snapshot.frame_id == "base_link"
    assert snapshot.center_m == pytest.approx((0.1, 0.2, 0.3))
    assert snapshot.dimensions_m == pytest.approx((0.06, 0.04, 0.02))
    assert snapshot.rotation_xyzw == pytest.approx((0.0, 0.0, 0.0, 1.0))


def test_marker_box_snapshot_reads_pcl_detector_cube_marker():
    snapshot = marker_box_snapshot_from_markers(
        _marker_array(_cube_marker(namespace="pcl_box_detector"))
    )

    assert snapshot is not None
    assert snapshot.frame_id == "base_link"
    assert snapshot.center_m == pytest.approx((0.1, 0.2, 0.3))
    assert snapshot.dimensions_m == pytest.approx((0.06, 0.04, 0.02))
    assert snapshot.rotation_xyzw == pytest.approx((0.0, 0.0, 0.0, 1.0))


def test_marker_box_snapshot_ignores_non_detector_markers_and_deleteall_only_arrays():
    ignored = _cube_marker(namespace="other")
    assert marker_box_snapshot_from_markers(_marker_array(ignored)) is None

    delete_all = _cube_marker(action=3)
    assert marker_box_snapshot_from_markers(_marker_array(delete_all)) is None


def test_marker_box_snapshot_uses_cube_after_clear_marker_in_same_array():
    delete_all = _cube_marker(action=3)

    snapshot = marker_box_snapshot_from_markers(_marker_array(delete_all, _cube_marker()))

    assert snapshot is not None
    assert snapshot.center_m == pytest.approx((0.1, 0.2, 0.3))


def test_marker_box_corners_frame_uses_marker_pose_and_scale():
    snapshot = marker_box_snapshot_from_markers(_marker_array(_cube_marker()))
    assert snapshot is not None

    corners = marker_box_corners_frame(snapshot)

    assert corners.shape == (8, 3)
    assert corners[:, 0].min() == pytest.approx(0.07)
    assert corners[:, 0].max() == pytest.approx(0.13)
    assert corners[:, 1].min() == pytest.approx(0.18)
    assert corners[:, 1].max() == pytest.approx(0.22)
    assert corners[:, 2].min() == pytest.approx(0.29)
    assert corners[:, 2].max() == pytest.approx(0.31)


def test_marker_box_footprint_and_axes_use_marker_center_plane():
    snapshot = marker_box_snapshot_from_markers(_marker_array(_cube_marker()))
    assert snapshot is not None

    footprint = marker_box_footprint_corners_frame(snapshot)
    axes = marker_box_axis_endpoints_frame(snapshot)

    assert footprint.shape == (4, 3)
    assert footprint[:, 0].min() == pytest.approx(0.07)
    assert footprint[:, 0].max() == pytest.approx(0.13)
    assert footprint[:, 1].min() == pytest.approx(0.18)
    assert footprint[:, 1].max() == pytest.approx(0.22)
    assert footprint[:, 2] == pytest.approx(np.full(4, 0.3))
    assert axes[0] == pytest.approx((0.1, 0.2, 0.3))
    assert axes[1] == pytest.approx((0.139, 0.2, 0.3))
    assert axes[2] == pytest.approx((0.1, 0.239, 0.3))
    assert axes[3] == pytest.approx((0.1, 0.2, 0.339))
    assert marker_box_yaw_rad(snapshot) == pytest.approx(0.0)


def test_project_camera_points_rejects_points_behind_camera():
    camera_model = CameraModel(
        frame_id="camera_color_optical_frame",
        width=200,
        height=120,
        fx=100.0,
        fy=100.0,
        cx=100.0,
        cy=60.0,
    )

    pixels, valid = project_camera_points(np.asarray([[0.0, 0.0, -1.0]], dtype=np.float64), camera_model)

    assert not valid[0]
    assert pixels[0] == pytest.approx((float("nan"), float("nan")), nan_ok=True)


def test_bgr_image_msg_payload_preserves_exact_canvas_bytes():
    image = np.asarray(
        [
            [[0, 1, 2], [3, 4, 5]],
            [[6, 7, 8], [9, 10, 11]],
        ],
        dtype=np.uint8,
    )

    height, width, step, data = bgr_image_msg_payload(image)

    assert height == 2
    assert width == 2
    assert step == 6
    assert data == image.tobytes()


def test_bgr_image_msg_payload_rejects_non_bgr_images():
    with pytest.raises(ValueError, match="HxWx3"):
        bgr_image_msg_payload(np.zeros((2, 2), dtype=np.uint8))


def test_best_pick_pose_msgs_by_label_keeps_highest_confidence_per_label():
    block_1_low = _pick_pose_msg(label="block_1", rank=1, confidence=0.4, point_count=40)
    block_2 = _pick_pose_msg(label="block_2", rank=2, confidence=0.6, point_count=60)
    block_1_high = _pick_pose_msg(label="block_1", rank=1, confidence=0.8, point_count=20)

    best = best_pick_pose_msgs_by_label((block_1_low, block_2, block_1_high))

    assert best == (block_1_high, block_2)


def test_best_pick_pose_msgs_by_label_uses_selected_and_points_as_tie_breakers():
    rank_1_plain = _pick_pose_msg(rank=1, confidence=0.7, point_count=100, selected=False)
    rank_1_selected = _pick_pose_msg(rank=1, confidence=0.7, point_count=10, selected=True)
    rank_2_low_points = _pick_pose_msg(rank=2, confidence=0.5, point_count=10)
    rank_2_high_points = _pick_pose_msg(rank=2, confidence=0.5, point_count=20)

    best = best_pick_pose_msgs_by_label(
        (rank_1_plain, rank_1_selected, rank_2_low_points, rank_2_high_points)
    )

    assert best == (rank_1_selected, rank_2_high_points)


def test_grid_line_positions_match_current_848x480_stream():
    assert grid_line_positions(848, 8) == (106, 212, 318, 424, 530, 636, 742)
    assert grid_line_positions(480, 6) == (80, 160, 240, 320, 400)


def test_grid_line_positions_use_runtime_image_size():
    assert grid_line_positions(320, 4) == (80, 160, 240)
    assert grid_line_positions(241, 3) == (80, 161)


def test_invalid_grid_divisions_fall_back_to_defaults():
    assert normalize_grid_divisions(0, 8) == 8
    assert normalize_grid_divisions(1, 6) == 6
    assert normalize_grid_divisions(5, 8) == 5


def test_dashed_line_segments_stay_within_line_bounds():
    segments = dashed_line_segments((106, 0), (106, 479), dash_px=10, gap_px=8)

    assert segments[0] == ((106, 0), (106, 10))
    assert segments[-1][1][1] <= 479
    assert all(start[0] == 106 and end[0] == 106 for start, end in segments)


def test_dashed_line_segments_rejects_diagonal_lines():
    with pytest.raises(ValueError, match="horizontal or vertical"):
        dashed_line_segments((0, 0), (10, 10))


def test_grid_cell_labels_identify_each_848x480_cell():
    labels = grid_cell_labels(848, 480, 8, 6)

    assert len(labels) == 48
    assert labels[0] == ("0,0", (6, 18))
    assert labels[1] == ("1,0", (112, 18))
    assert labels[8] == ("0,1", (6, 98))
    assert labels[-1] == ("7,5", (748, 418))


def test_grid_cell_labels_use_runtime_image_size():
    assert grid_cell_labels(320, 240, 4, 3) == (
        ("0,0", (6, 18)),
        ("1,0", (86, 18)),
        ("2,0", (166, 18)),
        ("3,0", (246, 18)),
        ("0,1", (6, 98)),
        ("1,1", (86, 98)),
        ("2,1", (166, 98)),
        ("3,1", (246, 98)),
        ("0,2", (6, 178)),
        ("1,2", (86, 178)),
        ("2,2", (166, 178)),
        ("3,2", (246, 178)),
    )


def test_label_at_image_point_selects_containing_box_nearest_center():
    targets = (
        ClickTarget(label="block_1", bbox_px=(0, 0, 100, 100)),
        ClickTarget(label="block_2", bbox_px=(40, 40, 140, 140)),
    )

    assert label_at_image_point(targets, 20, 20) == "block_1"
    assert label_at_image_point(targets, 120, 120) == "block_2"
    assert label_at_image_point(targets, 70, 70) == "block_1"
    assert label_at_image_point(targets, 200, 200) is None
