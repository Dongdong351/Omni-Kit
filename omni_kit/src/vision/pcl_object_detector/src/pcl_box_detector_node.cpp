#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

#include <Eigen/Geometry>
#include <geometry_msgs/msg/point.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <pcl/common/transforms.h>
#include <pcl_conversions/pcl_conversions.h>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <tf2/exceptions.h>
#include <tf2/time.h>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>
#include <voice_robot_interfaces/msg/vision_pick_pose_array.hpp>
#include <voice_robot_interfaces/srv/select_vision_pick_pose.hpp>
#include <yaml-cpp/yaml.h>

#include "pcl_object_detector/pcl_box_detector_core.hpp"

namespace pcl_object_detector
{
namespace
{

using std::placeholders::_1;
using Cloud = pcl::PointCloud<pcl::PointXYZ>;
using LabeledDetection = LabeledBoxDetection;

struct NodeConfig
{
  std::string base_frame = "base_link";
  std::string pointcloud_topic = "/camera/depth/color/points";
  std::string pick_pose_topic = "/vision/pick_pose";
  std::string pick_poses_topic = "/vision/pick_poses";
  std::string debug_markers_topic = "/vision/pick_debug_markers";
  double tf_timeout_sec = 0.2;
  int max_pick_pose_candidates = 10;
  double selection_max_tracking_distance_m = 0.06;
  double selection_lost_timeout_sec = 1.0;
  DetectorConfig detector;
  std::optional<TemporalFilterConfig> temporal_filter;
};

YAML::Node root_mapping(const YAML::Node & data)
{
  if (!data || !data.IsMap()) {
    throw std::runtime_error("vision picking YAML must contain a mapping.");
  }
  if (data["vision_picking"]) {
    return data["vision_picking"];
  }
  return data;
}

double number_or(const YAML::Node & node, const char * key, double default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  return node[key].as<double>();
}

int int_or(const YAML::Node & node, const char * key, int default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  return node[key].as<int>();
}

bool bool_or(const YAML::Node & node, const char * key, bool default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  return node[key].as<bool>();
}

std::vector<double> non_negative_vector_or(
  const YAML::Node & node,
  const char * key,
  const std::vector<double> & default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  const auto raw = node[key];
  if (!raw.IsSequence()) {
    throw std::runtime_error(std::string(key) + " must contain a list of non-negative numeric values.");
  }
  std::vector<double> values;
  values.reserve(raw.size());
  for (const auto & item : raw) {
    const double value = item.as<double>();
    if (value < 0.0 || !std::isfinite(value)) {
      throw std::runtime_error(std::string(key) + " values must be non-negative numbers.");
    }
    values.push_back(value);
  }
  return values;
}

std::string string_or(const YAML::Node & node, const char * key, const std::string & default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  const auto value = node[key].as<std::string>();
  if (value.empty()) {
    return default_value;
  }
  return value;
}

Range range_or(const YAML::Node & node, const char * key, const Range & default_value)
{
  if (!node || !node[key]) {
    return default_value;
  }
  const auto raw = node[key];
  if (!raw.IsSequence() || raw.size() != 2) {
    throw std::runtime_error(std::string(key) + " must contain exactly two numeric values.");
  }
  Range result{raw[0].as<double>(), raw[1].as<double>()};
  if (result.min >= result.max) {
    throw std::runtime_error(std::string(key) + " min must be smaller than max.");
  }
  return result;
}

void require_positive(double value, const std::string & key)
{
  if (value <= 0.0 || !std::isfinite(value)) {
    throw std::runtime_error(key + " must be positive.");
  }
}

void require_non_negative(double value, const std::string & key)
{
  if (value < 0.0 || !std::isfinite(value)) {
    throw std::runtime_error(key + " must be non-negative.");
  }
}

void require_positive_int(int value, const std::string & key)
{
  if (value <= 0) {
    throw std::runtime_error(key + " must be positive.");
  }
}

void parse_temporal_filter_config(const YAML::Node & detector_node, NodeConfig & config)
{
  const auto temporal = detector_node["temporal_filter"];
  if (!temporal) {
    return;
  }

  TemporalFilterConfig temporal_config;
  temporal_config.enabled = bool_or(temporal, "enabled", temporal_config.enabled);
  if (!temporal_config.enabled) {
    config.temporal_filter = temporal_config;
    return;
  }

  temporal_config.window_sec = number_or(temporal, "window_sec", temporal_config.window_sec);
  temporal_config.min_detections = int_or(temporal, "min_detections", temporal_config.min_detections);
  temporal_config.max_position_jump_m = number_or(
    temporal, "max_position_jump_m", temporal_config.max_position_jump_m);
  temporal_config.hold_last_sec = number_or(temporal, "hold_last_sec", temporal_config.hold_last_sec);
  require_positive(temporal_config.window_sec, "detector.temporal_filter.window_sec");
  require_positive_int(temporal_config.min_detections, "detector.temporal_filter.min_detections");
  require_positive(
    temporal_config.max_position_jump_m,
    "detector.temporal_filter.max_position_jump_m");
  require_non_negative(temporal_config.hold_last_sec, "detector.temporal_filter.hold_last_sec");

  const auto static_pose = temporal["static_pose"];
  if (static_pose) {
    temporal_config.static_pose.enabled = bool_or(
      static_pose, "enabled", temporal_config.static_pose.enabled);
    if (temporal_config.static_pose.enabled) {
      temporal_config.static_pose.settle_window_sec = number_or(
        static_pose, "settle_window_sec", temporal_config.static_pose.settle_window_sec);
      temporal_config.static_pose.settle_min_detections = int_or(
        static_pose, "settle_min_detections", temporal_config.static_pose.settle_min_detections);
      temporal_config.static_pose.settle_position_tolerance_m = number_or(
        static_pose,
        "settle_position_tolerance_m",
        temporal_config.static_pose.settle_position_tolerance_m);
      temporal_config.static_pose.settle_yaw_tolerance_rad = number_or(
        static_pose,
        "settle_yaw_tolerance_rad",
        temporal_config.static_pose.settle_yaw_tolerance_rad);
      temporal_config.static_pose.position_tolerance_m = number_or(
        static_pose, "position_tolerance_m", temporal_config.static_pose.position_tolerance_m);
      temporal_config.static_pose.yaw_tolerance_rad = number_or(
        static_pose, "yaw_tolerance_rad", temporal_config.static_pose.yaw_tolerance_rad);
      require_positive(
        temporal_config.static_pose.settle_window_sec,
        "detector.temporal_filter.static_pose.settle_window_sec");
      require_positive_int(
        temporal_config.static_pose.settle_min_detections,
        "detector.temporal_filter.static_pose.settle_min_detections");
      require_non_negative(
        temporal_config.static_pose.settle_position_tolerance_m,
        "detector.temporal_filter.static_pose.settle_position_tolerance_m");
      require_non_negative(
        temporal_config.static_pose.settle_yaw_tolerance_rad,
        "detector.temporal_filter.static_pose.settle_yaw_tolerance_rad");
      require_non_negative(
        temporal_config.static_pose.position_tolerance_m,
        "detector.temporal_filter.static_pose.position_tolerance_m");
      require_non_negative(
        temporal_config.static_pose.yaw_tolerance_rad,
        "detector.temporal_filter.static_pose.yaw_tolerance_rad");

      const auto refinement = static_pose["refinement"];
      if (refinement) {
        auto & refine_config = temporal_config.static_pose.refinement;
        refine_config.enabled = bool_or(refinement, "enabled", refine_config.enabled);
        refine_config.position_tolerance_m = number_or(
          refinement, "position_tolerance_m", refine_config.position_tolerance_m);
        refine_config.yaw_tolerance_rad = number_or(
          refinement, "yaw_tolerance_rad", refine_config.yaw_tolerance_rad);
        refine_config.ema_alpha = number_or(refinement, "ema_alpha", refine_config.ema_alpha);
        require_non_negative(
          refine_config.position_tolerance_m,
          "detector.temporal_filter.static_pose.refinement.position_tolerance_m");
        require_non_negative(
          refine_config.yaw_tolerance_rad,
          "detector.temporal_filter.static_pose.refinement.yaw_tolerance_rad");
        if (refine_config.ema_alpha <= 0.0 || refine_config.ema_alpha > 1.0) {
          throw std::runtime_error(
            "detector.temporal_filter.static_pose.refinement.ema_alpha must be > 0.0 and <= 1.0.");
        }
      }
    }
  }

  config.temporal_filter = temporal_config;
}

NodeConfig load_config(const std::string & path)
{
  const auto root = root_mapping(YAML::LoadFile(path));
  const auto detector_node = root["detector"];
  NodeConfig config;
  config.base_frame = string_or(root, "base_frame", config.base_frame);
  config.pointcloud_topic = string_or(root, "pointcloud_topic", config.pointcloud_topic);
  config.pick_pose_topic = string_or(detector_node, "pick_pose_topic", config.pick_pose_topic);
  config.pick_poses_topic = string_or(detector_node, "pick_poses_topic", config.pick_poses_topic);
  config.debug_markers_topic = string_or(detector_node, "debug_markers_topic", config.debug_markers_topic);
  config.tf_timeout_sec = number_or(detector_node, "tf_timeout_sec", config.tf_timeout_sec);
  config.max_pick_pose_candidates = int_or(
    detector_node, "max_pick_pose_candidates", config.max_pick_pose_candidates);
  if (config.max_pick_pose_candidates <= 0) {
    throw std::runtime_error("max_pick_pose_candidates must be positive.");
  }
  const auto selection = detector_node["selection"];
  config.selection_max_tracking_distance_m = number_or(
    selection, "max_tracking_distance_m", config.selection_max_tracking_distance_m);
  config.selection_lost_timeout_sec = number_or(
    selection, "lost_timeout_sec", config.selection_lost_timeout_sec);
  if (config.selection_max_tracking_distance_m <= 0.0 || config.selection_lost_timeout_sec <= 0.0) {
    throw std::runtime_error("detector.selection values must be positive.");
  }

  const auto roi = detector_node["roi"];
  config.detector.roi.x = range_or(roi, "x_m", config.detector.roi.x);
  config.detector.roi.y = range_or(roi, "y_m", config.detector.roi.y);
  config.detector.roi.z = range_or(roi, "z_m", config.detector.roi.z);
  config.detector.table_height_m = number_or(detector_node, "table_height_m", config.detector.table_height_m);
  config.detector.table_clearance_m = number_or(detector_node, "table_clearance_m", config.detector.table_clearance_m);
  config.detector.voxel_size_m = number_or(detector_node, "voxel_size_m", config.detector.voxel_size_m);
  config.detector.cluster_tolerance_m = number_or(
    detector_node, "cluster_tolerance_m", config.detector.cluster_tolerance_m);
  config.detector.min_cluster_points = int_or(detector_node, "min_cluster_points", config.detector.min_cluster_points);
  config.detector.max_cluster_points = int_or(detector_node, "max_cluster_points", config.detector.max_cluster_points);
  config.detector.min_planar_confidence = number_or(
    detector_node, "min_planar_confidence", config.detector.min_planar_confidence);
  config.detector.gripper_yaw_offset_rad = number_or(
    detector_node, "gripper_yaw_offset_rad", config.detector.gripper_yaw_offset_rad);

  const auto yaw_estimation = detector_node["yaw_estimation"];
  if (yaw_estimation) {
    const auto outlier_filter = yaw_estimation["outlier_filter"];
    if (outlier_filter) {
      auto & filter_config = config.detector.yaw_estimation.outlier_filter;
      filter_config.enabled = bool_or(outlier_filter, "enabled", filter_config.enabled);
      filter_config.radius_m = number_or(outlier_filter, "radius_m", filter_config.radius_m);
      filter_config.min_neighbors = int_or(
        outlier_filter, "min_neighbors", filter_config.min_neighbors);
      require_positive(filter_config.radius_m, "detector.yaw_estimation.outlier_filter.radius_m");
      require_positive_int(
        filter_config.min_neighbors,
        "detector.yaw_estimation.outlier_filter.min_neighbors");
    }

    const auto obb = yaw_estimation["obb"];
    if (obb) {
      auto & obb_config = config.detector.yaw_estimation.obb;
      obb_config.enabled = bool_or(obb, "enabled", obb_config.enabled);
      obb_config.max_agreement_rad = number_or(
        obb, "max_agreement_rad", obb_config.max_agreement_rad);
      require_positive(obb_config.max_agreement_rad, "detector.yaw_estimation.obb.max_agreement_rad");
    }
  }

  const auto expected = detector_node["expected_box"];
  if (expected) {
    config.detector.expected_box.enabled = true;
    config.detector.expected_box.length_m = number_or(expected, "length_m", config.detector.expected_box.length_m);
    config.detector.expected_box.width_m = number_or(expected, "width_m", config.detector.expected_box.width_m);
    config.detector.expected_box.height_m = number_or(expected, "height_m", config.detector.expected_box.height_m);
    config.detector.expected_box.planar_tolerance_m = number_or(
      expected, "planar_tolerance_m", config.detector.expected_box.planar_tolerance_m);
    config.detector.expected_box.min_observed_long_m = number_or(
      expected, "min_observed_long_m", config.detector.expected_box.min_observed_long_m);
    config.detector.expected_box.min_observed_short_m = number_or(
      expected, "min_observed_short_m", config.detector.expected_box.min_observed_short_m);
    config.detector.expected_box.use_known_height_for_pose = bool_or(
      expected, "use_known_height_for_pose", config.detector.expected_box.use_known_height_for_pose);

    const auto partial = expected["partial_visibility"];
    if (partial) {
      config.detector.expected_box.partial_visibility.enabled = bool_or(partial, "enabled", true);
      config.detector.expected_box.partial_visibility.min_cluster_points = int_or(
        partial, "min_cluster_points", config.detector.expected_box.partial_visibility.min_cluster_points);
      config.detector.expected_box.partial_visibility.min_observed_long_m = number_or(
        partial, "min_observed_long_m", config.detector.expected_box.partial_visibility.min_observed_long_m);
      config.detector.expected_box.partial_visibility.min_observed_short_m = number_or(
        partial, "min_observed_short_m", config.detector.expected_box.partial_visibility.min_observed_short_m);
      config.detector.expected_box.partial_visibility.min_planar_confidence = number_or(
        partial, "min_planar_confidence", config.detector.expected_box.partial_visibility.min_planar_confidence);
    }
  }

  const auto pick_z = detector_node["pick_z"];
  if (pick_z) {
    config.detector.pick_z.top_offset_m = number_or(pick_z, "top_offset_m", config.detector.pick_z.top_offset_m);
    config.detector.pick_z.top_percentile = number_or(pick_z, "top_percentile", config.detector.pick_z.top_percentile);
    config.detector.pick_z.use_expected_box_top = bool_or(
      pick_z, "use_expected_box_top", config.detector.pick_z.use_expected_box_top);
    config.detector.pick_z.support_heights_m = non_negative_vector_or(
      pick_z, "support_heights_m", config.detector.pick_z.support_heights_m);
    config.detector.pick_z.support_snap_tolerance_m = number_or(
      pick_z, "support_snap_tolerance_m", config.detector.pick_z.support_snap_tolerance_m);
    if (config.detector.pick_z.support_snap_tolerance_m < 0.0) {
      throw std::runtime_error("support_snap_tolerance_m must be non-negative.");
    }
  }
  parse_temporal_filter_config(detector_node, config);
  return config;
}

geometry_msgs::msg::Quaternion top_down_quaternion(double yaw_rad)
{
  const double cos_yaw = std::cos(yaw_rad);
  const double sin_yaw = std::sin(yaw_rad);
  Eigen::Matrix3d rotation;
  rotation << cos_yaw, sin_yaw, 0.0,
    sin_yaw, -cos_yaw, 0.0,
    0.0, 0.0, -1.0;
  Eigen::Quaterniond q(rotation);
  q.normalize();
  geometry_msgs::msg::Quaternion msg;
  msg.x = q.x();
  msg.y = q.y();
  msg.z = q.z();
  msg.w = q.w();
  return msg;
}

geometry_msgs::msg::Quaternion marker_quaternion(double yaw_rad)
{
  geometry_msgs::msg::Quaternion msg;
  msg.x = 0.0;
  msg.y = 0.0;
  msg.z = std::sin(yaw_rad * 0.5);
  msg.w = std::cos(yaw_rad * 0.5);
  return msg;
}

}  // namespace

class PclBoxDetectorNode : public rclcpp::Node
{
public:
  PclBoxDetectorNode()
  : Node("pcl_box_detector"),
    tf_buffer_(this->get_clock()),
    tf_listener_(tf_buffer_)
  {
    const auto default_config_file = std::string("");
    this->declare_parameter("config_file", default_config_file);
    const auto config_file = this->get_parameter("config_file").as_string();
    if (config_file.empty()) {
      throw std::runtime_error("config_file parameter must be set.");
    }
    config_ = load_config(config_file);
    label_tracker_.emplace(config_.selection_max_tracking_distance_m);
    reset_temporal_filter();

    pose_pub_ = this->create_publisher<geometry_msgs::msg::PoseStamped>(config_.pick_pose_topic, 10);
    marker_pub_ = this->create_publisher<visualization_msgs::msg::MarkerArray>(
      config_.debug_markers_topic, 10);
    poses_pub_ = this->create_publisher<voice_robot_interfaces::msg::VisionPickPoseArray>(
      config_.pick_poses_topic, 10);
    select_srv_ = this->create_service<voice_robot_interfaces::srv::SelectVisionPickPose>(
      "/vision/select_pick_pose",
      std::bind(&PclBoxDetectorNode::on_select_pick_pose, this, std::placeholders::_1, std::placeholders::_2));
    cloud_sub_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(
      config_.pointcloud_topic,
      rclcpp::SensorDataQoS(),
      std::bind(&PclBoxDetectorNode::on_cloud, this, _1));

    RCLCPP_INFO(
      get_logger(),
      "PCL box detector ready: input=%s base_frame=%s pick_pose=%s pick_poses=%s markers=%s pick_z=top-%.1fmm",
      config_.pointcloud_topic.c_str(),
      config_.base_frame.c_str(),
      config_.pick_pose_topic.c_str(),
      config_.pick_poses_topic.c_str(),
      config_.debug_markers_topic.c_str(),
      config_.detector.pick_z.top_offset_m * 1000.0);
  }

private:
  void on_cloud(const sensor_msgs::msg::PointCloud2::SharedPtr msg)
  {
    try {
      Cloud cloud;
      pcl::fromROSMsg(*msg, cloud);
      Cloud cloud_base = transform_to_base(cloud, msg->header.frame_id);
      const auto result = detect_single_box(cloud_base, config_.detector);
      latest_labeled_ = label_candidates(result.candidates);
      latest_result_ = result;
      latest_stamp_ = msg->header.stamp;
      const auto selected = update_selection(latest_labeled_, this->now());
      publish_pick_poses(result, latest_labeled_, selected, msg->header.stamp);
      if (!selected.has_value()) {
        reset_temporal_filter();
        publish_clear_markers(msg->header.stamp);
        if (!result.detection) {
          RCLCPP_WARN_THROTTLE(
            get_logger(), *get_clock(), 2000,
            "PCL box detection skipped: %s; finite=%d roi=%d downsampled=%d clusters=%d",
            result.reason.c_str(),
            result.finite_point_count,
            result.roi_point_count,
            result.downsampled_point_count,
            result.cluster_count);
        }
        return;
      }

      const auto temporal_status = temporal_status_for(selected->detection, this->now().seconds());
      const auto publish_decision =
        selected_detection_for_pick_pose_publish(selected->detection, temporal_status);
      if (!publish_decision.detection) {
        publish_clear_markers(msg->header.stamp);
        return;
      }
      publish_pick_pose(*publish_decision.detection, msg->header.stamp);
      publish_debug_markers(*publish_decision.detection, msg->header.stamp);
    } catch (const std::exception & exc) {
      publish_clear_markers(msg->header.stamp);
      RCLCPP_WARN_THROTTLE(
        get_logger(), *get_clock(), 2000,
        "PCL box detector callback failed: %s", exc.what());
    }
  }

  Cloud transform_to_base(const Cloud & cloud, const std::string & source_frame)
  {
    if (source_frame.empty()) {
      throw std::runtime_error("PointCloud2 header.frame_id is empty.");
    }
    if (source_frame == config_.base_frame || source_frame == "/" + config_.base_frame) {
      return cloud;
    }

    const auto transform = tf_buffer_.lookupTransform(
      config_.base_frame,
      source_frame,
      tf2::TimePointZero,
      tf2::durationFromSec(config_.tf_timeout_sec));
    const auto & translation = transform.transform.translation;
    const auto & rotation = transform.transform.rotation;

    const Eigen::Translation3f eigen_translation(
      static_cast<float>(translation.x),
      static_cast<float>(translation.y),
      static_cast<float>(translation.z));
    const Eigen::Quaternionf eigen_rotation(
      static_cast<float>(rotation.w),
      static_cast<float>(rotation.x),
      static_cast<float>(rotation.y),
      static_cast<float>(rotation.z));
    const Eigen::Affine3f eigen_transform = eigen_translation * eigen_rotation.normalized();

    Cloud output;
    pcl::transformPointCloud(cloud, output, eigen_transform);
    return output;
  }

  void publish_pick_pose(const BoxDetection & detection, const rclcpp::Time & stamp)
  {
    pose_pub_->publish(pose_stamped_from_detection(detection, stamp));
  }

  TemporalFilterStatus temporal_status_for(const BoxDetection & detection, double now_sec)
  {
    if (!temporal_filter_) {
      return TemporalFilterStatus{
        detection,
        "raw",
        1,
        "temporal filter disabled",
        false};
    }
    return temporal_filter_->update(std::optional<BoxDetection>(detection), now_sec);
  }

  void reset_temporal_filter()
  {
    if (config_.temporal_filter) {
      temporal_filter_.emplace(*config_.temporal_filter);
    } else {
      temporal_filter_.reset();
    }
  }

  geometry_msgs::msg::PoseStamped pose_stamped_from_detection(
    const BoxDetection & detection,
    const rclcpp::Time & stamp) const
  {
    geometry_msgs::msg::PoseStamped msg;
    msg.header.stamp = stamp;
    msg.header.frame_id = config_.base_frame;
    msg.pose.position.x = detection.pick_position_m.x();
    msg.pose.position.y = detection.pick_position_m.y();
    msg.pose.position.z = detection.pick_position_m.z();
    msg.pose.orientation = top_down_quaternion(detection.yaw_rad);
    return msg;
  }

  std::vector<LabeledDetection> label_candidates(const std::vector<BoxDetection> & candidates)
  {
    if (!label_tracker_) {
      throw std::runtime_error("stable label tracker is not initialized.");
    }
    return label_tracker_->label_detections(candidates, config_.max_pick_pose_candidates);
  }

  std::optional<LabeledDetection> update_selection(
    const std::vector<LabeledDetection> & candidates,
    const rclcpp::Time & now)
  {
    if (!selected_center_) {
      selection_state_ = "unselected";
      selected_label_.clear();
      return std::nullopt;
    }
    if (candidates.empty()) {
      return mark_selection_lost(now);
    }
    const auto match = std::find_if(
      candidates.begin(), candidates.end(),
      [&](const LabeledDetection & item) { return item.label == selected_label_; });
    if (match != candidates.end()) {
      selected_center_ = match->detection.marker_center_m;
      selection_state_ = "tracking";
      selected_last_seen_ = now;
      return *match;
    }
    return mark_selection_lost(now);
  }

  std::optional<LabeledDetection> mark_selection_lost(const rclcpp::Time & now)
  {
    if (!selected_last_seen_ ||
      (now - *selected_last_seen_).seconds() > config_.selection_lost_timeout_sec)
    {
      clear_selection();
      return std::nullopt;
    }
    selection_state_ = "lost";
    return std::nullopt;
  }

  void clear_selection()
  {
    selected_center_.reset();
    selected_last_seen_.reset();
    selected_label_.clear();
    selection_state_ = "unselected";
  }

  void publish_pick_poses(
    const DetectionResult & result,
    const std::vector<LabeledDetection> & labeled,
    const std::optional<LabeledDetection> & selected,
    const rclcpp::Time & stamp)
  {
    voice_robot_interfaces::msg::VisionPickPoseArray msg;
    msg.header.stamp = stamp;
    msg.header.frame_id = config_.base_frame;
    msg.has_selection = selected_center_.has_value();
    msg.selected_label = selected ? selected->label : selected_label_;
    msg.selection_state = selection_state_;
    msg.reason = result.reason;
    msg.cluster_count = static_cast<std::uint32_t>(std::max(result.cluster_count, 0));
    msg.candidate_count = static_cast<std::uint32_t>(std::max(result.candidate_count, 0));
    msg.detections.reserve(labeled.size());
    for (const auto & item : labeled) {
      voice_robot_interfaces::msg::VisionPickPose pose_msg;
      pose_msg.label = item.label;
      pose_msg.rank = static_cast<std::uint32_t>(item.rank);
      pose_msg.pick_pose = pose_stamped_from_detection(item.detection, stamp);
      pose_msg.center_m.x = item.detection.marker_center_m.x();
      pose_msg.center_m.y = item.detection.marker_center_m.y();
      pose_msg.center_m.z = item.detection.marker_center_m.z();
      pose_msg.dimensions_m.x = item.detection.dimensions_m.x();
      pose_msg.dimensions_m.y = item.detection.dimensions_m.y();
      pose_msg.dimensions_m.z = item.detection.dimensions_m.z();
      pose_msg.yaw_rad = item.detection.yaw_rad;
      pose_msg.long_axis_yaw_rad = item.detection.long_axis_yaw_rad;
      pose_msg.confidence = item.detection.confidence;
      pose_msg.point_count = item.detection.point_count;
      pose_msg.support_snapped = item.detection.support_snapped;
      pose_msg.support_height_m = item.detection.support_height_m;
      pose_msg.yaw_source = item.detection.yaw_source;
      pose_msg.yaw_confidence = item.detection.yaw_confidence;
      pose_msg.selected = selected && selected->label == item.label;
      msg.detections.push_back(pose_msg);
    }
    poses_pub_->publish(msg);
  }

  void on_select_pick_pose(
    const std::shared_ptr<voice_robot_interfaces::srv::SelectVisionPickPose::Request> request,
    std::shared_ptr<voice_robot_interfaces::srv::SelectVisionPickPose::Response> response)
  {
    if (request->clear_selection) {
      clear_selection();
      reset_temporal_filter();
      publish_latest_pick_poses_after_selection_change(std::nullopt);
      response->success = true;
      response->message = "selection cleared";
      return;
    }
    const auto match = std::find_if(
      latest_labeled_.begin(), latest_labeled_.end(),
      [&](const LabeledDetection & item) { return item.label == request->label; });
    if (match == latest_labeled_.end()) {
      response->success = false;
      response->message = "label not found: " + request->label;
      return;
    }
    selected_center_ = match->detection.marker_center_m;
    selected_label_ = match->label;
    selection_state_ = "selected";
    selected_last_seen_ = this->now();
    reset_temporal_filter();
    publish_latest_pick_poses_after_selection_change(std::optional<LabeledDetection>(*match));
    const auto stamp = latest_stamp_.value_or(this->now());
    publish_clear_markers(stamp);
    response->success = true;
    response->selected_label = selected_label_;
    response->selected_pose = pose_stamped_from_detection(match->detection, stamp);
    response->message = "selected " + selected_label_;
  }

  void publish_latest_pick_poses_after_selection_change(
    const std::optional<LabeledDetection> & selected)
  {
    if (!latest_result_ || !latest_stamp_) {
      return;
    }
    publish_pick_poses(*latest_result_, latest_labeled_, selected, *latest_stamp_);
  }

  void publish_clear_markers(const rclcpp::Time & stamp)
  {
    visualization_msgs::msg::Marker marker;
    marker.header.stamp = stamp;
    marker.header.frame_id = config_.base_frame;
    marker.action = visualization_msgs::msg::Marker::DELETEALL;
    visualization_msgs::msg::MarkerArray markers;
    markers.markers.push_back(marker);
    marker_pub_->publish(markers);
  }

  void publish_debug_markers(const BoxDetection & detection, const rclcpp::Time & stamp)
  {
    visualization_msgs::msg::Marker clear;
    clear.header.stamp = stamp;
    clear.header.frame_id = config_.base_frame;
    clear.action = visualization_msgs::msg::Marker::DELETEALL;

    visualization_msgs::msg::Marker cube;
    cube.header.stamp = stamp;
    cube.header.frame_id = config_.base_frame;
    cube.ns = "pcl_box_detector";
    cube.id = 0;
    cube.type = visualization_msgs::msg::Marker::CUBE;
    cube.action = visualization_msgs::msg::Marker::ADD;
    cube.pose.position.x = detection.marker_center_m.x();
    cube.pose.position.y = detection.marker_center_m.y();
    cube.pose.position.z = detection.marker_center_m.z();
    cube.pose.orientation = marker_quaternion(detection.long_axis_yaw_rad);
    cube.scale.x = detection.dimensions_m.x();
    cube.scale.y = detection.dimensions_m.y();
    cube.scale.z = detection.dimensions_m.z();
    cube.color.r = 0.1f;
    cube.color.g = 0.9f;
    cube.color.b = 0.3f;
    cube.color.a = 0.35f;

    visualization_msgs::msg::Marker arrow;
    arrow.header.stamp = stamp;
    arrow.header.frame_id = config_.base_frame;
    arrow.ns = "pcl_box_detector";
    arrow.id = 1;
    arrow.type = visualization_msgs::msg::Marker::ARROW;
    arrow.action = visualization_msgs::msg::Marker::ADD;
    arrow.scale.x = 0.01;
    arrow.scale.y = 0.025;
    arrow.scale.z = 0.025;
    arrow.color.r = 0.1f;
    arrow.color.g = 0.2f;
    arrow.color.b = 1.0f;
    arrow.color.a = 0.9f;

    geometry_msgs::msg::Point start;
    start.x = detection.pick_position_m.x();
    start.y = detection.pick_position_m.y();
    start.z = detection.pick_position_m.z();
    geometry_msgs::msg::Point end;
    end.x = start.x + std::cos(detection.yaw_rad) * std::max(detection.dimensions_m.y(), 0.04);
    end.y = start.y + std::sin(detection.yaw_rad) * std::max(detection.dimensions_m.y(), 0.04);
    end.z = start.z;
    arrow.points = {start, end};

    visualization_msgs::msg::MarkerArray markers;
    markers.markers = {clear, cube, arrow};
    marker_pub_->publish(markers);
  }

  NodeConfig config_;
  std::optional<StableLabelTracker> label_tracker_;
  tf2_ros::Buffer tf_buffer_;
  tf2_ros::TransformListener tf_listener_;
  rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr pose_pub_;
  rclcpp::Publisher<voice_robot_interfaces::msg::VisionPickPoseArray>::SharedPtr poses_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr marker_pub_;
  rclcpp::Service<voice_robot_interfaces::srv::SelectVisionPickPose>::SharedPtr select_srv_;
  rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr cloud_sub_;
  std::vector<LabeledDetection> latest_labeled_;
  std::optional<DetectionResult> latest_result_;
  std::optional<rclcpp::Time> latest_stamp_;
  std::optional<Eigen::Vector3d> selected_center_;
  std::optional<rclcpp::Time> selected_last_seen_;
  std::string selected_label_;
  std::string selection_state_ = "unselected";
  std::optional<TemporalBoxFilter> temporal_filter_;
};

}  // namespace pcl_object_detector

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  try {
    rclcpp::spin(std::make_shared<pcl_object_detector::PclBoxDetectorNode>());
  } catch (const std::exception & exc) {
    std::cerr << "pcl_box_detector failed: " << exc.what() << std::endl;
    rclcpp::shutdown();
    return 1;
  }
  rclcpp::shutdown();
  return 0;
}
