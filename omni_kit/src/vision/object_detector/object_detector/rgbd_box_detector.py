from __future__ import annotations

import sys
import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from object_detector.box_detector import BoxDetection, DetectionResult, detect_single_box
from object_detector.image_assist import (
    CameraModel,
    camera_model_from_info,
    detect_single_box_with_image_assist,
    image_msg_to_bgr,
)
from object_detector.temporal_filter import TemporalBoxFilter, TemporalFilterStatus
from object_detector.transforms import Transform
from object_detector.vision_config import (
    VisionPickingConfig,
    load_vision_picking_config,
    with_image_assist_pnp_correction_enabled,
)
from object_detector.vision_pick_selection import (
    LabeledDetection,
    StableLabelTracker,
    VisionPickSelectionTracker,
)


@dataclass(frozen=True)
class PickPosePublishDecision:
    detection: BoxDetection | None
    state: str
    reason: str
    sample_count: int
    publishable: bool


def default_vision_config_file() -> str:
    try:
        from ament_index_python.packages import get_package_share_directory  # type: ignore

        return str(Path(get_package_share_directory("object_detector")) / "config" / "vision_picking.yaml")
    except Exception:
        return str(Path(__file__).resolve().parents[1] / "config" / "vision_picking.yaml")


def pnp_correction_enabled_parameter_override(node) -> bool | None:
    try:
        from rcl_interfaces.msg import ParameterDescriptor  # type: ignore

        parameter = node.declare_parameter(
            "pnp_correction_enabled",
            descriptor=ParameterDescriptor(dynamic_typing=True),
        )
    except ImportError:
        parameter = node.declare_parameter("pnp_correction_enabled")
    value = getattr(parameter, "value", None)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"", "auto", "config", "default", "yaml"}:
            return None
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise ValueError("pnp_correction_enabled must be true, false, or auto.")


def _pointcloud2_to_xyz_array(cloud) -> np.ndarray:
    from sensor_msgs_py import point_cloud2  # type: ignore

    points = point_cloud2.read_points(cloud, field_names=("x", "y", "z"), skip_nans=True)
    if hasattr(points, "dtype") and getattr(points.dtype, "names", None):
        if len(points) == 0:
            return np.empty((0, 3), dtype=np.float64)
        return np.column_stack((points["x"], points["y"], points["z"])).astype(np.float64, copy=False)
    if hasattr(points, "ndim") and getattr(points, "ndim", 0) == 2:
        return np.asarray(points[:, :3], dtype=np.float64)
    return np.asarray([(point[0], point[1], point[2]) for point in points], dtype=np.float64)


def _set_quaternion(msg, quaternion_xyzw: tuple[float, float, float, float]) -> None:
    msg.x = float(quaternion_xyzw[0])
    msg.y = float(quaternion_xyzw[1])
    msg.z = float(quaternion_xyzw[2])
    msg.w = float(quaternion_xyzw[3])


def selected_detection_for_pick_pose_publish(
    selected: LabeledDetection,
    temporal_status: TemporalFilterStatus,
) -> PickPosePublishDecision:
    if temporal_status.detection is not None:
        return PickPosePublishDecision(
            detection=temporal_status.detection,
            state=temporal_status.state,
            reason=temporal_status.reason,
            sample_count=temporal_status.sample_count,
            publishable=True,
        )
    if temporal_status.allow_raw_fallback:
        return PickPosePublishDecision(
            detection=selected.detection,
            state=temporal_status.state,
            reason=temporal_status.reason,
            sample_count=temporal_status.sample_count,
            publishable=True,
        )
    return PickPosePublishDecision(
        detection=None,
        state=temporal_status.state,
        reason=temporal_status.reason,
        sample_count=temporal_status.sample_count,
        publishable=False,
    )


class RgbdBoxDetectorNode:
    def __init__(self):
        import rclpy  # type: ignore
        from geometry_msgs.msg import PoseStamped  # type: ignore
        from rclpy.qos import qos_profile_sensor_data  # type: ignore
        from sensor_msgs.msg import CameraInfo, Image, PointCloud2  # type: ignore
        from tf2_ros import Buffer, TransformListener  # type: ignore
        from visualization_msgs.msg import MarkerArray  # type: ignore
        from voice_robot_interfaces.msg import VisionPickPoseArray  # type: ignore
        from voice_robot_interfaces.srv import SelectVisionPickPose  # type: ignore

        self._rclpy = rclpy
        self._node = rclpy.create_node("rgbd_box_detector")
        self._node.declare_parameter("config_file", default_vision_config_file())
        pnp_correction_enabled = pnp_correction_enabled_parameter_override(self._node)
        self._config_file = self._node.get_parameter("config_file").get_parameter_value().string_value
        self._config: VisionPickingConfig = with_image_assist_pnp_correction_enabled(
            load_vision_picking_config(self._config_file),
            pnp_correction_enabled,
        )
        self._last_warning_at = 0.0
        self._latest_image: np.ndarray | None = None
        self._latest_image_at = 0.0
        self._latest_camera_model: CameraModel | None = None
        self._latest_labeled_detections: tuple[LabeledDetection, ...] = ()
        self._latest_result: DetectionResult | None = None
        self._latest_stamp = None
        self._label_tracker = StableLabelTracker(
            max_tracking_distance_m=self._config.detector.selection.max_tracking_distance_m
        )
        self._selection = VisionPickSelectionTracker()
        self._temporal_filter = (
            TemporalBoxFilter(self._config.detector.temporal_filter)
            if self._config.detector.temporal_filter is not None
            else None
        )

        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self._node)
        self._pose_pub = self._node.create_publisher(PoseStamped, self._config.detector.pick_pose_topic, 10)
        self._poses_pub = self._node.create_publisher(
            VisionPickPoseArray,
            self._config.detector.pick_poses_topic,
            10,
        )
        self._marker_pub = self._node.create_publisher(MarkerArray, self._config.detector.debug_markers_topic, 10)
        self._select_srv = self._node.create_service(
            SelectVisionPickPose,
            "/vision/select_pick_pose",
            self._on_select_pick_pose,
        )
        self._subscription = self._node.create_subscription(
            PointCloud2,
            self._config.pointcloud_topic,
            self._on_cloud,
            qos_profile_sensor_data,
        )
        self._image_sub = None
        self._camera_info_sub = None
        if self._config.image_assist is not None and self._config.image_assist.enabled:
            self._image_sub = self._node.create_subscription(
                Image,
                self._config.image_assist.image_topic,
                self._on_image,
                qos_profile_sensor_data,
            )
            self._camera_info_sub = self._node.create_subscription(
                CameraInfo,
                self._config.image_assist.camera_info_topic,
                self._on_camera_info,
                qos_profile_sensor_data,
            )
        image_assist_enabled = (
            self._config.image_assist.enabled
            if self._config.image_assist is not None
            else False
        )
        configured_pnp_correction_enabled = (
            self._config.image_assist.pnp_correction.enabled
            if self._config.image_assist is not None
            else False
        )
        self._node.get_logger().info(
            "RGB-D box detector ready: "
            f"input={self._config.pointcloud_topic} base_frame={self._config.base_frame} "
            f"pick_pose={self._config.detector.pick_pose_topic} "
            f"pick_poses={self._config.detector.pick_poses_topic} "
            f"markers={self._config.detector.debug_markers_topic} "
            f"image_assist={image_assist_enabled} "
            f"pnp_correction={configured_pnp_correction_enabled}"
        )

    def spin(self) -> None:
        self._rclpy.spin(self._node)

    def destroy(self) -> None:
        self._node.destroy_node()

    def _warn_throttled(self, message: str, interval_sec: float = 2.0) -> None:
        now = time.monotonic()
        if now - self._last_warning_at >= interval_sec:
            self._node.get_logger().warn(message)
            self._last_warning_at = now

    def _on_image(self, image_msg) -> None:
        try:
            self._latest_image = image_msg_to_bgr(image_msg)
            self._latest_image_at = time.monotonic()
        except Exception as exc:
            self._warn_throttled(f"RGB-D box detector image conversion failed: {exc}")

    def _on_camera_info(self, camera_info) -> None:
        try:
            self._latest_camera_model = camera_model_from_info(camera_info, self._config.camera_frame)
        except Exception as exc:
            self._warn_throttled(f"RGB-D box detector camera info parse failed: {exc}")

    def _cloud_in_base_frame(self, cloud):
        from rclpy.duration import Duration  # type: ignore
        from rclpy.time import Time  # type: ignore
        from tf2_sensor_msgs.tf2_sensor_msgs import do_transform_cloud  # type: ignore
        from tf2_ros import TransformException  # type: ignore

        source_frame = str(cloud.header.frame_id).strip()
        if not source_frame:
            raise RuntimeError("PointCloud2 header.frame_id is empty.")
        if source_frame == self._config.base_frame:
            return cloud

        try:
            transform = self._tf_buffer.lookup_transform(
                self._config.base_frame,
                source_frame,
                Time(),
                timeout=Duration(seconds=self._config.detector.tf_timeout_sec),
            )
        except TransformException as exc:
            raise RuntimeError(f"TF lookup failed {self._config.base_frame} <- {source_frame}: {exc}") from exc
        return do_transform_cloud(cloud, transform)

    def _base_to_camera_transform(self, camera_frame: str) -> Transform:
        from rclpy.duration import Duration  # type: ignore
        from rclpy.time import Time  # type: ignore
        from tf2_ros import TransformException  # type: ignore

        try:
            transform = self._tf_buffer.lookup_transform(
                camera_frame,
                self._config.base_frame,
                Time(),
                timeout=Duration(seconds=self._config.detector.tf_timeout_sec),
            )
        except TransformException as exc:
            raise RuntimeError(f"TF lookup failed {camera_frame} <- {self._config.base_frame}: {exc}") from exc
        transform_msg = transform.transform
        translation = transform_msg.translation
        rotation = transform_msg.rotation
        return Transform.from_quaternion_translation(
            (rotation.x, rotation.y, rotation.z, rotation.w),
            (translation.x, translation.y, translation.z),
        )

    def _image_assist_inputs(self) -> tuple[np.ndarray | None, CameraModel | None, Transform | None]:
        image_config = self._config.image_assist
        if image_config is None or not image_config.enabled:
            return None, None, None
        if self._latest_image is None or self._latest_camera_model is None:
            return None, None, None
        if time.monotonic() - self._latest_image_at > image_config.max_image_age_sec:
            return None, None, None
        try:
            base_to_camera = self._base_to_camera_transform(self._latest_camera_model.frame_id)
        except Exception as exc:
            self._warn_throttled(f"RGB-D box detector image assist TF unavailable: {exc}")
            return None, None, None
        return self._latest_image, self._latest_camera_model, base_to_camera

    def _on_cloud(self, cloud) -> None:
        try:
            cloud_base = self._cloud_in_base_frame(cloud)
            points = _pointcloud2_to_xyz_array(cloud_base)
            image_bgr, camera_model, base_to_camera = self._image_assist_inputs()
            if self._config.image_assist is not None and self._config.image_assist.enabled:
                result = detect_single_box_with_image_assist(
                    points,
                    self._config.detector,
                    self._config.image_assist,
                    image_bgr=image_bgr,
                    camera_model=camera_model,
                    base_to_camera=base_to_camera,
                )
            else:
                result = detect_single_box(points, self._config.detector)
            now_sec = time.monotonic()
            labeled = self._labeled_result_candidates(result)
            selected = self._selection.update(
                labeled,
                now_sec,
                max_tracking_distance_m=self._config.detector.selection.max_tracking_distance_m,
                lost_timeout_sec=self._config.detector.selection.lost_timeout_sec,
            )
            self._latest_labeled_detections = labeled
            self._latest_result = result
            self._latest_stamp = cloud.header.stamp

            if selected is None:
                self._reset_temporal_filter()
                self._publish_pick_poses(result, labeled, selected, cloud.header.stamp)
                self._publish_clear_markers(cloud.header.stamp)
                if result.detection is None:
                    self._warn_throttled(
                        "RGB-D box detection skipped: "
                        f"{result.reason}; finite={result.finite_point_count} "
                        f"roi={result.roi_point_count} downsampled={result.downsampled_point_count} "
                        f"clusters={result.cluster_count}"
                    )
                return

            temporal_status = self._temporal_status(selected.detection, now_sec)
            publish_decision = selected_detection_for_pick_pose_publish(selected, temporal_status)
            self._publish_pick_poses(
                result,
                labeled,
                selected,
                cloud.header.stamp,
                publish_decision=publish_decision,
            )
            if not publish_decision.publishable or publish_decision.detection is None:
                self._publish_clear_markers(cloud.header.stamp)
                return
            self._publish_pick_pose(publish_decision.detection, cloud.header.stamp)
            self._publish_debug_markers(publish_decision.detection, cloud.header.stamp)
        except Exception as exc:
            self._publish_clear_markers(cloud.header.stamp)
            self._warn_throttled(f"RGB-D box detector callback failed: {exc}")

    def _temporal_status(self, detection: BoxDetection | None, now_sec: float) -> TemporalFilterStatus:
        if self._temporal_filter is None:
            return TemporalFilterStatus(
                detection=detection,
                state="raw",
                sample_count=1 if detection is not None else 0,
                reason="temporal filter disabled",
            )
        return self._temporal_filter.update(detection, now_sec)

    def _reset_temporal_filter(self) -> None:
        if self._config.detector.temporal_filter is None:
            self._temporal_filter = None
        else:
            self._temporal_filter = TemporalBoxFilter(self._config.detector.temporal_filter)

    def _labeled_result_candidates(self, result: DetectionResult) -> tuple[LabeledDetection, ...]:
        candidates = list(result.candidates)
        if result.detection is not None:
            if candidates:
                candidates[0] = result.detection
            else:
                candidates.append(result.detection)
        return self._label_tracker.label_detections(
            candidates,
            max_count=self._config.detector.max_pick_pose_candidates,
        )

    def _pose_stamped_from_detection(self, detection: BoxDetection, stamp):
        from geometry_msgs.msg import PoseStamped  # type: ignore

        msg = PoseStamped()
        msg.header.stamp = stamp
        msg.header.frame_id = self._config.base_frame
        msg.pose.position.x = float(detection.pick_position_m[0])
        msg.pose.position.y = float(detection.pick_position_m[1])
        msg.pose.position.z = float(detection.pick_position_m[2])
        _set_quaternion(msg.pose.orientation, detection.pose_rotation_xyzw)
        return msg

    @staticmethod
    def _set_vector3(msg, values: tuple[float, float, float]) -> None:
        msg.x = float(values[0])
        msg.y = float(values[1])
        msg.z = float(values[2])

    def _vision_pick_pose_msg(
        self,
        candidate: LabeledDetection,
        selected_label: str,
        stamp,
        *,
        selected_detection: BoxDetection | None = None,
    ):
        from voice_robot_interfaces.msg import VisionPickPose  # type: ignore

        is_selected = candidate.label == selected_label
        detection = selected_detection if is_selected and selected_detection is not None else candidate.detection
        msg = VisionPickPose()
        msg.label = candidate.label
        msg.rank = int(candidate.rank)
        msg.pick_pose = self._pose_stamped_from_detection(detection, stamp)
        self._set_vector3(msg.center_m, detection.center_m)
        self._set_vector3(msg.dimensions_m, detection.dimensions_m)
        msg.yaw_rad = float(detection.yaw_rad)
        msg.long_axis_yaw_rad = float(detection.long_axis_yaw_rad)
        msg.confidence = float(detection.confidence)
        msg.point_count = int(detection.point_count)
        msg.support_snapped = bool(detection.support_snapped)
        msg.support_height_m = float(detection.support_height_m)
        msg.yaw_source = str(detection.yaw_source)
        msg.yaw_confidence = (
            float(detection.yaw_confidence)
            if detection.yaw_confidence is not None
            else -1.0
        )
        msg.selected = bool(is_selected)
        return msg

    def _publish_pick_poses(
        self,
        result: DetectionResult,
        labeled: tuple[LabeledDetection, ...],
        selected: LabeledDetection | None,
        stamp,
        *,
        publish_decision: PickPosePublishDecision | None = None,
    ) -> None:
        from voice_robot_interfaces.msg import VisionPickPoseArray  # type: ignore

        selected_label = selected.label if selected is not None else self._selection.selected_label
        selected_detection = publish_decision.detection if publish_decision is not None else None
        msg = VisionPickPoseArray()
        msg.header.stamp = stamp
        msg.header.frame_id = self._config.base_frame
        msg.detections = [
            self._vision_pick_pose_msg(
                candidate,
                selected_label,
                stamp,
                selected_detection=selected_detection,
            )
            for candidate in labeled
        ]
        msg.has_selection = self._selection.has_selection
        msg.selected_label = selected_label
        msg.selection_state = self._selection.state
        msg.reason = result.reason
        msg.cluster_count = int(result.cluster_count)
        msg.candidate_count = int(result.candidate_count)
        self._set_selected_pose_status(msg, selected_label, publish_decision)
        self._poses_pub.publish(msg)

    def _publish_pick_pose(self, detection: BoxDetection, stamp) -> None:
        self._pose_pub.publish(self._pose_stamped_from_detection(detection, stamp))

    def _set_selected_pose_status(
        self,
        msg,
        selected_label: str,
        publish_decision: PickPosePublishDecision | None,
    ) -> None:
        if publish_decision is None:
            publishable = False
            state = self._selection.state if selected_label else "unselected"
            reason = (
                "waiting for selected pose temporal update"
                if selected_label
                else "no selected vision block"
            )
            sample_count = 0
        else:
            publishable = bool(publish_decision.publishable)
            state = publish_decision.state
            reason = publish_decision.reason
            sample_count = int(publish_decision.sample_count)

        if hasattr(msg, "selected_pose_publishable"):
            msg.selected_pose_publishable = publishable
        if hasattr(msg, "selected_pose_state"):
            msg.selected_pose_state = str(state)
        if hasattr(msg, "selected_pose_reason"):
            msg.selected_pose_reason = str(reason)
        if hasattr(msg, "selected_pose_sample_count"):
            msg.selected_pose_sample_count = sample_count

    def _on_select_pick_pose(self, request, response):
        if bool(request.clear_selection):
            self._selection.clear()
            self._reset_temporal_filter()
            self._publish_latest_pick_poses_after_selection_change()
            response.success = True
            response.selected_label = ""
            response.message = "selection cleared"
            return response

        label = str(request.label).strip()
        if not label:
            response.success = False
            response.message = "label is required"
            return response
        stamp = self._latest_stamp
        if stamp is None or not self._latest_labeled_detections:
            response.success = False
            response.message = "no vision pick candidates available"
            return response

        selected = self._selection.select(label, self._latest_labeled_detections, time.monotonic())
        if selected is None:
            response.success = False
            response.message = f"label not found: {label}"
            return response
        self._reset_temporal_filter()
        self._publish_latest_pick_poses_after_selection_change(selected)
        self._publish_clear_markers(stamp)
        response.success = True
        response.selected_label = selected.label
        response.selected_pose = self._pose_stamped_from_detection(selected.detection, stamp)
        response.message = f"selected {selected.label}"
        return response

    def _publish_latest_pick_poses_after_selection_change(
        self,
        selected: LabeledDetection | None = None,
    ) -> None:
        if self._latest_result is None or self._latest_stamp is None:
            return
        self._publish_pick_poses(
            self._latest_result,
            self._latest_labeled_detections,
            selected,
            self._latest_stamp,
        )

    def _publish_clear_markers(self, stamp) -> None:
        from visualization_msgs.msg import Marker, MarkerArray  # type: ignore

        marker = Marker()
        marker.header.stamp = stamp
        marker.header.frame_id = self._config.base_frame
        marker.action = Marker.DELETEALL
        self._marker_pub.publish(MarkerArray(markers=[marker]))

    def _publish_debug_markers(self, detection: BoxDetection, stamp) -> None:
        from geometry_msgs.msg import Point  # type: ignore
        from visualization_msgs.msg import Marker, MarkerArray  # type: ignore

        clear = Marker()
        clear.header.stamp = stamp
        clear.header.frame_id = self._config.base_frame
        clear.action = Marker.DELETEALL

        cube = Marker()
        cube.header.stamp = stamp
        cube.header.frame_id = self._config.base_frame
        cube.ns = "rgbd_box_detector"
        cube.id = 0
        cube.type = Marker.CUBE
        cube.action = Marker.ADD
        cube.pose.position.x = float(detection.center_m[0])
        cube.pose.position.y = float(detection.center_m[1])
        cube.pose.position.z = float(detection.center_m[2])
        _set_quaternion(cube.pose.orientation, detection.marker_rotation_xyzw)
        cube.scale.x = float(detection.dimensions_m[0])
        cube.scale.y = float(detection.dimensions_m[1])
        cube.scale.z = float(detection.dimensions_m[2])
        cube.color.r = 0.1
        cube.color.g = 0.9
        cube.color.b = 0.3
        cube.color.a = 0.35

        arrow = Marker()
        arrow.header.stamp = stamp
        arrow.header.frame_id = self._config.base_frame
        arrow.ns = "rgbd_box_detector"
        arrow.id = 1
        arrow.type = Marker.ARROW
        arrow.action = Marker.ADD
        arrow.scale.x = 0.01
        arrow.scale.y = 0.025
        arrow.scale.z = 0.025
        arrow.color.r = 0.1
        arrow.color.g = 0.2
        arrow.color.b = 1.0
        arrow.color.a = 0.9
        start = Point()
        start.x, start.y, start.z = (float(value) for value in detection.pick_position_m)
        end = Point()
        end.x = start.x + math.cos(detection.yaw_rad) * max(detection.dimensions_m[1], 0.04)
        end.y = start.y + math.sin(detection.yaw_rad) * max(detection.dimensions_m[1], 0.04)
        end.z = start.z
        arrow.points = [start, end]

        self._marker_pub.publish(MarkerArray(markers=[clear, cube, arrow]))


def main(args: list[str] | None = None) -> int:
    import rclpy  # type: ignore
    from rclpy.executors import ExternalShutdownException  # type: ignore

    rclpy.init(args=args)
    node = None
    try:
        node = RgbdBoxDetectorNode()
        node.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        return 0
    except Exception as exc:
        print(f"rgbd_box_detector failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if node is not None:
            node.destroy()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
