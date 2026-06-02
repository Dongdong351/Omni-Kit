#pragma once

#include <deque>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <Eigen/Dense>
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>

namespace pcl_object_detector
{

struct Range
{
  double min = 0.0;
  double max = 0.0;
};

struct RoiConfig
{
  Range x{-0.7, 0.7};
  Range y{-0.7, 0.7};
  Range z{0.0, 1.2};
};

struct PartialVisibilityConfig
{
  bool enabled = false;
  int min_cluster_points = 15;
  double min_observed_long_m = 0.025;
  double min_observed_short_m = 0.010;
  double min_planar_confidence = 0.20;
};

struct ExpectedBoxConfig
{
  bool enabled = false;
  double length_m = 0.06;
  double width_m = 0.04;
  double height_m = 0.02;
  double planar_tolerance_m = 0.025;
  double min_observed_long_m = 0.035;
  double min_observed_short_m = 0.015;
  bool use_known_height_for_pose = true;
  PartialVisibilityConfig partial_visibility;
};

struct PickZConfig
{
  double top_offset_m = 0.010;
  double top_percentile = 0.95;
  bool use_expected_box_top = true;
  std::vector<double> support_heights_m;
  double support_snap_tolerance_m = 0.006;
};

struct YawOutlierFilterConfig
{
  bool enabled = true;
  double radius_m = 0.006;
  int min_neighbors = 3;
};

struct ObbYawConfig
{
  bool enabled = true;
  double max_agreement_rad = 0.0872665;
};

struct YawEstimationConfig
{
  YawOutlierFilterConfig outlier_filter;
  ObbYawConfig obb;
};

struct DetectorConfig
{
  RoiConfig roi;
  double table_height_m = 0.0;
  double table_clearance_m = 0.010;
  double voxel_size_m = 0.002;
  double cluster_tolerance_m = 0.035;
  int min_cluster_points = 30;
  int max_cluster_points = 20000;
  double min_planar_confidence = 0.35;
  double gripper_yaw_offset_rad = 0.0;
  ExpectedBoxConfig expected_box;
  PickZConfig pick_z;
  YawEstimationConfig yaw_estimation;
};

struct StaticPoseRefinementConfig
{
  bool enabled = true;
  double position_tolerance_m = 0.003;
  double yaw_tolerance_rad = 0.03491;
  double ema_alpha = 0.1;
};

struct StaticPoseConfig
{
  bool enabled = false;
  double settle_window_sec = 0.5;
  int settle_min_detections = 3;
  double settle_position_tolerance_m = 0.010;
  double settle_yaw_tolerance_rad = 0.17453;
  double position_tolerance_m = 0.015;
  double yaw_tolerance_rad = 0.17453;
  StaticPoseRefinementConfig refinement;
};

struct TemporalFilterConfig
{
  bool enabled = true;
  double window_sec = 2.0;
  int min_detections = 3;
  double max_position_jump_m = 0.03;
  double hold_last_sec = 1.0;
  StaticPoseConfig static_pose;
};

struct BoxDetection
{
  Eigen::Vector3d pick_position_m = Eigen::Vector3d::Zero();
  Eigen::Vector3d marker_center_m = Eigen::Vector3d::Zero();
  Eigen::Vector3d dimensions_m = Eigen::Vector3d::Zero();
  double yaw_rad = 0.0;
  double long_axis_yaw_rad = 0.0;
  double confidence = 0.0;
  int point_count = 0;
  bool support_snapped = false;
  double support_height_m = 0.0;
  std::string yaw_source = "pointcloud_pca";
  double yaw_confidence = -1.0;
};

struct TemporalFilterStatus
{
  std::optional<BoxDetection> detection;
  std::string state = "miss";
  int sample_count = 0;
  std::string reason;
  bool allow_raw_fallback = false;
};

struct PickPosePublishDecision
{
  std::optional<BoxDetection> detection;
  std::string state;
};

struct DetectionResult
{
  std::optional<BoxDetection> detection;
  std::vector<BoxDetection> candidates;
  std::string reason = "not run";
  int input_point_count = 0;
  int finite_point_count = 0;
  int roi_point_count = 0;
  int downsampled_point_count = 0;
  int cluster_count = 0;
  int candidate_count = 0;
};

struct LabeledBoxDetection
{
  std::string label;
  int rank = 0;
  BoxDetection detection;
};

class StableLabelTracker
{
public:
  explicit StableLabelTracker(double max_tracking_distance_m);

  std::vector<LabeledBoxDetection> label_detections(
    const std::vector<BoxDetection> & detections,
    int max_count);

private:
  struct Track
  {
    int rank = 0;
    Eigen::Vector3d center_m = Eigen::Vector3d::Zero();
    int last_seen_frame = 0;
  };

  double max_tracking_distance_m_ = 0.0;
  int next_rank_ = 1;
  int frame_index_ = 0;
  std::vector<Track> tracks_;
};

class TemporalBoxFilter
{
public:
  explicit TemporalBoxFilter(TemporalFilterConfig config);

  TemporalFilterStatus update(
    const std::optional<BoxDetection> & detection,
    double now_sec);
  TemporalFilterStatus update(
    const BoxDetection & detection,
    double now_sec);

private:
  TemporalFilterStatus update_rolling(
    const std::optional<BoxDetection> & detection,
    double now_sec);
  TemporalFilterStatus update_static_pose(
    const std::optional<BoxDetection> & detection,
    double now_sec);
  TemporalFilterStatus update_static_before_lock(
    const BoxDetection & detection,
    double now_sec);
  TemporalFilterStatus update_static_after_lock(
    const BoxDetection & detection,
    double now_sec);
  TemporalFilterStatus static_miss_status(
    double now_sec,
    const std::string & reason,
    const std::string & state) const;
  std::optional<BoxDetection> refine_static_pose(
    const BoxDetection & detection,
    double position_delta,
    double yaw_delta) const;
  void prune(double now_sec);
  void prune_static(double now_sec);

  TemporalFilterConfig config_;
  std::deque<std::pair<double, BoxDetection>> history_;
  std::optional<BoxDetection> last_stable_;
  double last_stable_time_sec_ = 0.0;
};

DetectionResult detect_single_box(
  const pcl::PointCloud<pcl::PointXYZ> & cloud,
  const DetectorConfig & config);

BoxDetection average_detections(const std::vector<BoxDetection> & detections);
PickPosePublishDecision selected_detection_for_pick_pose_publish(
  const BoxDetection & selected,
  const TemporalFilterStatus & temporal_status);
double normalize_angle(double angle_rad);
double axis_delta(double a_rad, double b_rad);

}  // namespace pcl_object_detector
