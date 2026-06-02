from __future__ import annotations

import math
from pathlib import Path

import pytest

from object_detector.ur5_kinematics import JOINT_NAMES, PICK_READY_JOINT_POSITIONS_RAD
from object_detector.vision_config import (
    load_vision_picking_config,
    parse_vision_picking_config,
    with_image_assist_pnp_correction_enabled,
)


def test_parse_vision_picking_config_keeps_pick_ready_defaults():
    config = parse_vision_picking_config(
        {
            "vision_picking": {
                "base_frame": "base_link",
                "tool_frame": "tool0",
                "camera_frame": "camera_color_optical_frame",
                "pointcloud_topic": "/camera/depth/color/points",
                "detector": {
                    "roi": {
                        "x_m": [-0.5, 0.5],
                        "y_m": [-0.4, 0.4],
                        "z_m": [0.0, 0.8],
                    },
                    "table_height_m": 0.12,
                    "min_cluster_points": 20,
                    "max_cluster_points": 1000,
                },
                "scan_pose": {
                    "name": "PICK_READY",
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        }
    )

    assert config.scan_pose.name == "PICK_READY"
    assert config.scan_pose.joint_positions_rad == pytest.approx(
        (0.0, -math.pi / 2.0, math.pi / 2.0, -math.pi / 2.0, -math.pi / 2.0, 0.0)
    )
    assert config.pointcloud_topic == "/camera/depth/color/points"
    assert config.detector.roi.x_m == pytest.approx((-0.5, 0.5))
    assert config.detector.roi.y_m == pytest.approx((-0.4, 0.4))
    assert config.detector.roi.z_m == pytest.approx((0.0, 0.8))
    assert config.detector.table_height_m == pytest.approx(0.12)
    assert config.detector.min_cluster_points == 20
    assert config.detector.max_cluster_points == 1000
    assert config.detector.pick_z.top_offset_m == pytest.approx(0.010)
    assert config.detector.pick_z.top_percentile == pytest.approx(0.95)
    assert config.detector.pick_z.use_expected_box_top is True
    assert config.detector.expected_box is None
    assert config.detector.temporal_filter is None
    assert config.detector.pick_poses_topic == "/vision/pick_poses"
    assert config.detector.max_pick_pose_candidates == 10
    assert config.detector.selection.max_tracking_distance_m == pytest.approx(0.06)
    assert config.detector.selection.lost_timeout_sec == pytest.approx(1.0)
    assert config.image_assist is None


def test_parse_vision_picking_config_accepts_expected_box_prior_and_temporal_filter():
    config = parse_vision_picking_config(
        {
            "vision_picking": {
                "detector": {
                    "expected_box": {
                        "length_m": 0.06,
                        "width_m": 0.04,
                        "height_m": 0.02,
                        "planar_tolerance_m": 0.025,
                        "min_observed_long_m": 0.035,
                        "min_observed_short_m": 0.015,
                        "use_known_height_for_pose": True,
                        "partial_visibility": {
                            "enabled": True,
                            "min_cluster_points": 12,
                            "min_observed_long_m": 0.025,
                            "min_observed_short_m": 0.010,
                            "min_planar_confidence": 0.2,
                        },
                    },
                    "temporal_filter": {
                        "enabled": True,
                        "window_sec": 2.0,
                        "min_detections": 3,
                        "max_position_jump_m": 0.03,
                        "hold_last_sec": 1.0,
                        "static_pose": {
                            "enabled": True,
                            "settle_window_sec": 0.5,
                            "settle_min_detections": 3,
                            "settle_position_tolerance_m": 0.010,
                            "settle_yaw_tolerance_rad": 0.17453,
                            "position_tolerance_m": 0.015,
                            "yaw_tolerance_rad": 0.17453,
                            "refinement": {
                                "enabled": True,
                                "position_tolerance_m": 0.003,
                                "yaw_tolerance_rad": 0.03491,
                                "ema_alpha": 0.1,
                                "min_ema_alpha": 0.02,
                                "ema_alpha_decay_rate": 0.85,
                            },
                        },
                        "yaw_smoothing": {
                            "enabled": True,
                            "deadband_rad": 0.05236,
                            "ema_alpha": 0.25,
                        },
                    },
                    "pick_z": {
                        "top_offset_m": 0.012,
                        "top_percentile": 0.90,
                        "use_expected_box_top": False,
                        "support_heights_m": [0.0, 0.016],
                        "support_snap_tolerance_m": 0.006,
                    },
                    "pick_poses_topic": "/vision/pick_poses_custom",
                    "max_pick_pose_candidates": 4,
                    "selection": {
                        "max_tracking_distance_m": 0.08,
                        "lost_timeout_sec": 1.5,
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        }
    )

    expected_box = config.detector.expected_box
    assert expected_box is not None
    assert expected_box.length_m == pytest.approx(0.06)
    assert expected_box.width_m == pytest.approx(0.04)
    assert expected_box.height_m == pytest.approx(0.02)
    assert expected_box.use_known_height_for_pose is True
    partial_visibility = expected_box.partial_visibility
    assert partial_visibility is not None
    assert partial_visibility.enabled is True
    assert partial_visibility.min_cluster_points == 12
    assert partial_visibility.min_observed_long_m == pytest.approx(0.025)
    assert partial_visibility.min_observed_short_m == pytest.approx(0.010)
    assert partial_visibility.min_planar_confidence == pytest.approx(0.2)
    temporal_filter = config.detector.temporal_filter
    assert temporal_filter is not None
    assert temporal_filter.enabled is True
    assert temporal_filter.window_sec == pytest.approx(2.0)
    assert temporal_filter.min_detections == 3
    assert temporal_filter.max_position_jump_m == pytest.approx(0.03)
    assert temporal_filter.hold_last_sec == pytest.approx(1.0)
    static_pose = temporal_filter.static_pose
    assert static_pose is not None
    assert static_pose.enabled is True
    assert static_pose.settle_window_sec == pytest.approx(0.5)
    assert static_pose.settle_min_detections == 3
    assert static_pose.settle_position_tolerance_m == pytest.approx(0.010)
    assert static_pose.settle_yaw_tolerance_rad == pytest.approx(0.17453)
    assert static_pose.position_tolerance_m == pytest.approx(0.015)
    assert static_pose.yaw_tolerance_rad == pytest.approx(0.17453)
    assert static_pose.refinement is not None
    assert static_pose.refinement.enabled is True
    assert static_pose.refinement.position_tolerance_m == pytest.approx(0.003)
    assert static_pose.refinement.yaw_tolerance_rad == pytest.approx(0.03491)
    assert static_pose.refinement.ema_alpha == pytest.approx(0.1)
    assert static_pose.refinement.min_ema_alpha == pytest.approx(0.02)
    assert static_pose.refinement.ema_alpha_decay_rate == pytest.approx(0.85)
    yaw_smoothing = temporal_filter.yaw_smoothing
    assert yaw_smoothing is not None
    assert yaw_smoothing.enabled is True
    assert yaw_smoothing.deadband_rad == pytest.approx(0.05236)
    assert yaw_smoothing.ema_alpha == pytest.approx(0.25)
    assert config.detector.pick_z.top_offset_m == pytest.approx(0.012)
    assert config.detector.pick_z.top_percentile == pytest.approx(0.90)
    assert config.detector.pick_z.use_expected_box_top is False
    assert config.detector.pick_z.support_heights_m == pytest.approx((0.0, 0.016))
    assert config.detector.pick_z.support_snap_tolerance_m == pytest.approx(0.006)
    assert config.detector.pick_poses_topic == "/vision/pick_poses_custom"
    assert config.detector.max_pick_pose_candidates == 4
    assert config.detector.selection.max_tracking_distance_m == pytest.approx(0.08)
    assert config.detector.selection.lost_timeout_sec == pytest.approx(1.5)


def test_parse_vision_picking_config_reorders_named_scan_joints():
    reversed_names = list(reversed(JOINT_NAMES))
    reversed_positions = list(reversed(PICK_READY_JOINT_POSITIONS_RAD))

    config = parse_vision_picking_config(
        {
            "scan_pose": {
                "name": "field_checked_scan",
                "joint_names": reversed_names,
                "joint_positions_rad": reversed_positions,
            }
        }
    )

    assert config.scan_pose.joint_positions_rad == pytest.approx(PICK_READY_JOINT_POSITIONS_RAD)


def test_parse_vision_picking_config_accepts_image_assist_masks_and_yaw_fusion():
    config = parse_vision_picking_config(
        {
            "vision_picking": {
                "image_assist": {
                    "enabled": True,
                    "image_topic": "/camera/color/image_raw",
                    "camera_info_topic": "/camera/color/camera_info",
                    "max_image_age_sec": 0.4,
                    "hsv_masks": [
                        {
                            "name": "black_block",
                            "lower": [0, 0, 0],
                            "upper": [179, 255, 80],
                        },
                        {
                            "name": "blue_block",
                            "lower": [95, 80, 40],
                            "upper": [130, 255, 255],
                        },
                    ],
                    "min_contour_area_px": 90,
                    "morph_kernel_px": 3,
                    "yaw_fusion": {
                        "enabled": True,
                        "image_yaw_weight": 0.7,
                    },
                    "pnp_correction": {
                        "enabled": True,
                        "center_axes": "xy",
                        "replacement_policy": "aggressive",
                        "iterations_count": 120,
                        "ransac_reprojection_error_px": 7.5,
                        "confidence": 0.98,
                        "min_inliers": 4,
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        }
    )

    image_assist = config.image_assist
    assert image_assist is not None
    assert image_assist.enabled is True
    assert image_assist.image_topic == "/camera/color/image_raw"
    assert image_assist.camera_info_topic == "/camera/color/camera_info"
    assert image_assist.max_image_age_sec == pytest.approx(0.4)
    assert len(image_assist.hsv_masks) == 2
    assert image_assist.hsv_masks[0].name == "black_block"
    assert image_assist.hsv_masks[0].lower == (0, 0, 0)
    assert image_assist.hsv_masks[0].upper == (179, 255, 80)
    assert image_assist.min_contour_area_px == pytest.approx(90)
    assert image_assist.morph_kernel_px == 3
    assert image_assist.yaw_fusion.enabled is True
    assert image_assist.yaw_fusion.image_yaw_weight == pytest.approx(0.7)
    assert image_assist.pnp_correction.enabled is True
    assert image_assist.pnp_correction.center_axes == "xy"
    assert image_assist.pnp_correction.replacement_policy == "aggressive"
    assert image_assist.pnp_correction.iterations_count == 120
    assert image_assist.pnp_correction.ransac_reprojection_error_px == pytest.approx(7.5)
    assert image_assist.pnp_correction.confidence == pytest.approx(0.98)
    assert image_assist.pnp_correction.min_inliers == 4


def test_parse_vision_picking_config_rejects_bad_scan_joint_count():
    with pytest.raises(ValueError, match="joint_names"):
        parse_vision_picking_config(
            {
                "scan_pose": {
                    "joint_names": ["joint_a"],
                    "joint_positions_rad": [0.0],
                }
            }
        )


def test_parse_vision_picking_config_rejects_bad_detector_range():
    with pytest.raises(ValueError, match="x_m"):
        parse_vision_picking_config(
            {
                "detector": {
                    "roi": {
                        "x_m": [0.5, -0.5],
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_yaw_smoothing_alpha():
    with pytest.raises(ValueError, match="ema_alpha"):
        parse_vision_picking_config(
            {
                "detector": {
                    "temporal_filter": {
                        "enabled": True,
                        "yaw_smoothing": {
                            "enabled": True,
                            "ema_alpha": 1.5,
                        },
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_refinement_min_alpha():
    with pytest.raises(ValueError, match="min_ema_alpha"):
        parse_vision_picking_config(
            {
                "detector": {
                    "temporal_filter": {
                        "enabled": True,
                        "static_pose": {
                            "enabled": True,
                            "refinement": {
                                "enabled": True,
                                "ema_alpha": 0.1,
                                "min_ema_alpha": 0.2,
                            },
                        },
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_refinement_decay_rate():
    with pytest.raises(ValueError, match="ema_alpha_decay_rate"):
        parse_vision_picking_config(
            {
                "detector": {
                    "temporal_filter": {
                        "enabled": True,
                        "static_pose": {
                            "enabled": True,
                            "refinement": {
                                "enabled": True,
                                "ema_alpha_decay_rate": 0.0,
                            },
                        },
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_partial_visibility_confidence():
    with pytest.raises(ValueError, match="partial_visibility.min_planar_confidence"):
        parse_vision_picking_config(
            {
                "detector": {
                    "expected_box": {
                        "partial_visibility": {
                            "enabled": True,
                            "min_planar_confidence": 1.5,
                        },
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_pick_z_percentile():
    with pytest.raises(ValueError, match="pick_z.top_percentile"):
        parse_vision_picking_config(
            {
                "detector": {
                    "pick_z": {
                        "top_percentile": 1.5,
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_pnp_center_axes():
    with pytest.raises(ValueError, match="pnp_correction.center_axes"):
        parse_vision_picking_config(
            {
                "image_assist": {
                    "enabled": True,
                    "pnp_correction": {
                        "center_axes": "xyz",
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_support_heights():
    with pytest.raises(ValueError, match="support_heights_m"):
        parse_vision_picking_config(
            {
                "detector": {
                    "pick_z": {
                        "support_heights_m": [0.0, -0.016],
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_parse_vision_picking_config_rejects_bad_support_snap_tolerance():
    with pytest.raises(ValueError, match="support_snap_tolerance_m"):
        parse_vision_picking_config(
            {
                "detector": {
                    "pick_z": {
                        "support_snap_tolerance_m": -0.001,
                    },
                },
                "scan_pose": {
                    "joint_names": list(JOINT_NAMES),
                    "joint_positions_rad": list(PICK_READY_JOINT_POSITIONS_RAD),
                },
            }
        )


def test_default_vision_picking_config_uses_support_height_snap():
    config_path = Path(__file__).resolve().parents[1] / "config" / "vision_picking.yaml"
    config = load_vision_picking_config(config_path)

    assert config.detector.pick_z.use_expected_box_top is False
    assert config.detector.pick_z.support_heights_m == pytest.approx((0.0, 0.016))
    assert config.detector.pick_z.support_snap_tolerance_m == pytest.approx(0.006)
    assert config.detector.expected_box is not None
    assert config.detector.expected_box.partial_visibility is not None
    assert config.detector.expected_box.partial_visibility.enabled is False
    assert config.detector.temporal_filter is not None
    assert config.detector.temporal_filter.window_sec == pytest.approx(8.0)
    assert config.detector.temporal_filter.min_detections == 3
    assert config.detector.temporal_filter.hold_last_sec == pytest.approx(6.0)
    assert config.detector.temporal_filter.static_pose is not None
    assert config.detector.temporal_filter.static_pose.enabled is True
    assert config.detector.temporal_filter.static_pose.settle_window_sec == pytest.approx(6.0)
    assert config.detector.temporal_filter.static_pose.settle_min_detections == 3
    assert config.detector.temporal_filter.static_pose.refinement is not None
    assert config.detector.temporal_filter.static_pose.refinement.min_ema_alpha == pytest.approx(0.02)
    assert config.detector.temporal_filter.static_pose.refinement.ema_alpha_decay_rate == pytest.approx(0.85)


def test_with_image_assist_pnp_correction_enabled_overrides_only_pnp_enabled():
    config_path = Path(__file__).resolve().parents[1] / "config" / "vision_picking.yaml"
    config = load_vision_picking_config(config_path)
    assert config.image_assist is not None
    assert config.image_assist.pnp_correction.enabled is True

    disabled = with_image_assist_pnp_correction_enabled(config, False)

    assert disabled.image_assist is not None
    assert disabled.image_assist.pnp_correction.enabled is False
    assert disabled.image_assist.yaw_fusion == config.image_assist.yaw_fusion
    assert disabled.detector == config.detector
    assert config.image_assist.pnp_correction.enabled is True
    assert with_image_assist_pnp_correction_enabled(config, None) is config
