#include <cmath>
#include <optional>
#include <string>
#include <vector>

#include <gtest/gtest.h>

#include "pcl_object_detector/pcl_box_detector_core.hpp"

namespace
{

using pcl_object_detector::DetectorConfig;
using pcl_object_detector::StableLabelTracker;
using pcl_object_detector::TemporalBoxFilter;
using pcl_object_detector::TemporalFilterConfig;
using pcl_object_detector::axis_delta;
using pcl_object_detector::detect_single_box;
using pcl_object_detector::selected_detection_for_pick_pose_publish;

pcl::PointCloud<pcl::PointXYZ> rotated_box_points(
  double center_x,
  double center_y,
  double center_z,
  double length_m,
  double width_m,
  double height_m,
  double yaw_rad)
{
  pcl::PointCloud<pcl::PointXYZ> cloud;
  const int x_count = 24;
  const int y_count = 10;
  const int z_count = 4;
  const double cos_yaw = std::cos(yaw_rad);
  const double sin_yaw = std::sin(yaw_rad);
  for (int ix = 0; ix < x_count; ++ix) {
    const double x = -length_m * 0.5 + length_m * static_cast<double>(ix) / (x_count - 1);
    for (int iy = 0; iy < y_count; ++iy) {
      const double y = -width_m * 0.5 + width_m * static_cast<double>(iy) / (y_count - 1);
      for (int iz = 0; iz < z_count; ++iz) {
        const double z = -height_m * 0.5 + height_m * static_cast<double>(iz) / (z_count - 1);
        pcl::PointXYZ point;
        point.x = static_cast<float>(center_x + x * cos_yaw - y * sin_yaw);
        point.y = static_cast<float>(center_y + x * sin_yaw + y * cos_yaw);
        point.z = static_cast<float>(center_z + z);
        cloud.push_back(point);
      }
    }
  }
  cloud.width = static_cast<std::uint32_t>(cloud.size());
  cloud.height = 1;
  cloud.is_dense = true;
  return cloud;
}

pcl::PointCloud<pcl::PointXYZ> combined_cloud(
  const pcl::PointCloud<pcl::PointXYZ> & first,
  const pcl::PointCloud<pcl::PointXYZ> & second)
{
  auto cloud = first;
  cloud += second;
  cloud.width = static_cast<std::uint32_t>(cloud.size());
  cloud.height = 1;
  cloud.is_dense = true;
  return cloud;
}

void append_sparse_yaw_outliers(
  pcl::PointCloud<pcl::PointXYZ> & cloud,
  double center_x,
  double center_y,
  double center_z,
  double yaw_rad)
{
  const double cos_yaw = std::cos(yaw_rad);
  const double sin_yaw = std::sin(yaw_rad);
  for (int index = 0; index < 8; ++index) {
    const double local_x = -0.028 + static_cast<double>(index) * 0.008;
    const double local_y = 0.033;
    pcl::PointXYZ point;
    point.x = static_cast<float>(center_x + local_x * cos_yaw - local_y * sin_yaw);
    point.y = static_cast<float>(center_y + local_x * sin_yaw + local_y * cos_yaw);
    point.z = static_cast<float>(center_z + 0.010);
    cloud.push_back(point);
  }
  cloud.width = static_cast<std::uint32_t>(cloud.size());
  cloud.height = 1;
  cloud.is_dense = true;
}

DetectorConfig detector_config()
{
  DetectorConfig config;
  config.table_height_m = 0.0;
  config.table_clearance_m = 0.001;
  config.voxel_size_m = 0.001;
  config.cluster_tolerance_m = 0.035;
  config.min_cluster_points = 30;
  config.max_cluster_points = 10000;
  config.min_planar_confidence = 0.35;
  config.expected_box.enabled = true;
  config.expected_box.length_m = 0.06;
  config.expected_box.width_m = 0.04;
  config.expected_box.height_m = 0.02;
  config.expected_box.planar_tolerance_m = 0.025;
  config.expected_box.min_observed_long_m = 0.035;
  config.expected_box.min_observed_short_m = 0.015;
  config.expected_box.use_known_height_for_pose = true;
  config.expected_box.partial_visibility.enabled = true;
  config.expected_box.partial_visibility.min_cluster_points = 15;
  config.expected_box.partial_visibility.min_observed_long_m = 0.025;
  config.expected_box.partial_visibility.min_observed_short_m = 0.010;
  config.expected_box.partial_visibility.min_planar_confidence = 0.20;
  config.pick_z.top_offset_m = 0.010;
  config.pick_z.use_expected_box_top = true;
  return config;
}

DetectorConfig support_snap_detector_config()
{
  auto config = detector_config();
  config.table_clearance_m = 0.010;
  config.pick_z.use_expected_box_top = false;
  config.pick_z.support_heights_m = {0.0, 0.016};
  config.pick_z.support_snap_tolerance_m = 0.006;
  return config;
}

std::vector<std::string> labels_for(const std::vector<pcl_object_detector::LabeledBoxDetection> & detections)
{
  std::vector<std::string> labels;
  labels.reserve(detections.size());
  for (const auto & detection : detections) {
    labels.push_back(detection.label);
  }
  return labels;
}

std::vector<int> ranks_for(const std::vector<pcl_object_detector::LabeledBoxDetection> & detections)
{
  std::vector<int> ranks;
  ranks.reserve(detections.size());
  for (const auto & detection : detections) {
    ranks.push_back(detection.rank);
  }
  return ranks;
}

pcl_object_detector::BoxDetection detection_at(double x_m, double y_m, double z_m)
{
  pcl_object_detector::BoxDetection detection;
  detection.marker_center_m = Eigen::Vector3d(x_m, y_m, z_m);
  detection.pick_position_m = Eigen::Vector3d(x_m, y_m, z_m);
  detection.dimensions_m = Eigen::Vector3d(0.06, 0.04, 0.02);
  detection.yaw_rad = M_PI / 2.0;
  detection.long_axis_yaw_rad = 0.0;
  detection.confidence = 0.8;
  detection.point_count = 100;
  return detection;
}

pcl_object_detector::BoxDetection detection_at(
  double x_m,
  double y_m,
  double z_m,
  double long_axis_yaw_rad)
{
  auto detection = detection_at(x_m, y_m, z_m);
  detection.long_axis_yaw_rad = long_axis_yaw_rad;
  detection.yaw_rad = pcl_object_detector::normalize_angle(long_axis_yaw_rad + M_PI / 2.0);
  return detection;
}

TemporalFilterConfig static_temporal_config()
{
  TemporalFilterConfig config;
  config.hold_last_sec = 1.0;
  config.static_pose.enabled = true;
  config.static_pose.settle_window_sec = 0.5;
  config.static_pose.settle_min_detections = 3;
  config.static_pose.settle_position_tolerance_m = 0.010;
  config.static_pose.settle_yaw_tolerance_rad = 10.0 * M_PI / 180.0;
  config.static_pose.position_tolerance_m = 0.015;
  config.static_pose.yaw_tolerance_rad = 10.0 * M_PI / 180.0;
  config.static_pose.refinement.enabled = true;
  config.static_pose.refinement.position_tolerance_m = 0.003;
  config.static_pose.refinement.yaw_tolerance_rad = 2.0 * M_PI / 180.0;
  config.static_pose.refinement.ema_alpha = 0.1;
  return config;
}

}  // namespace

TEST(PclTemporalBoxFilter, WaitsUntilStaticDetectionSettlesBeforeLocking)
{
  TemporalBoxFilter filter(static_temporal_config());

  EXPECT_EQ(filter.update(detection_at(0.10, 0.0, 0.01), 0.0).state, "warming");
  EXPECT_EQ(filter.update(detection_at(0.13, 0.0, 0.01), 0.1).state, "warming");
  const auto settling = filter.update(detection_at(0.16, 0.0, 0.01), 0.2);
  EXPECT_EQ(settling.state, "settling");
  EXPECT_FALSE(settling.detection.has_value());

  EXPECT_EQ(filter.update(detection_at(0.20, 0.0, 0.01), 0.9).state, "warming");
  EXPECT_EQ(filter.update(detection_at(0.202, 0.0, 0.01), 1.0).state, "warming");
  const auto stable = filter.update(detection_at(0.201, 0.0, 0.01), 1.1);

  ASSERT_TRUE(stable.detection.has_value());
  EXPECT_EQ(stable.state, "stable");
  EXPECT_NEAR(stable.detection->marker_center_m.x(), 0.201, 0.001);
}

TEST(PclTemporalBoxFilter, RefinesSmallJitterAndRejectsOutlierUntilReacquired)
{
  TemporalBoxFilter filter(static_temporal_config());

  EXPECT_FALSE(filter.update(detection_at(0.200, 0.0, 0.01), 0.0).detection.has_value());
  EXPECT_FALSE(filter.update(detection_at(0.201, 0.0, 0.01), 0.1).detection.has_value());
  const auto locked = filter.update(detection_at(0.200, 0.0, 0.01), 0.2);
  ASSERT_TRUE(locked.detection.has_value());
  const double locked_x = locked.detection->marker_center_m.x();

  const auto refined = filter.update(
    detection_at(0.202, 0.0, 0.01, 1.0 * M_PI / 180.0),
    0.3);
  ASSERT_TRUE(refined.detection.has_value());
  EXPECT_EQ(refined.reason, "static pose locked + refinement ema");
  EXPECT_NEAR(refined.detection->marker_center_m.x(), locked_x + (0.202 - locked_x) * 0.1, 1e-6);
  EXPECT_NEAR(refined.detection->long_axis_yaw_rad, 0.1 * M_PI / 180.0, 0.02 * M_PI / 180.0);

  const auto held = filter.update(detection_at(0.240, 0.0, 0.01), 0.6);
  ASSERT_TRUE(held.detection.has_value());
  EXPECT_EQ(held.state, "held");
  EXPECT_NEAR(held.detection->marker_center_m.x(), refined.detection->marker_center_m.x(), 1e-6);

  const auto outlier = filter.update(detection_at(0.240, 0.0, 0.01), 1.4);
  EXPECT_EQ(outlier.state, "outlier");
  EXPECT_FALSE(outlier.detection.has_value());

  const auto reacquired = filter.update(detection_at(0.201, 0.0, 0.01), 1.5);
  ASSERT_TRUE(reacquired.detection.has_value());
  EXPECT_EQ(reacquired.state, "stable");
  EXPECT_NEAR(reacquired.detection->marker_center_m.x(), locked_x, 0.001);
}

TEST(PclTemporalBoxFilter, PublishDecisionUsesTemporalDetectionWhenAvailable)
{
  const auto selected = detection_at(0.20, 0.0, 0.01);
  pcl_object_detector::TemporalFilterStatus warming;
  warming.state = "warming";
  warming.allow_raw_fallback = true;
  const auto fallback = selected_detection_for_pick_pose_publish(selected, warming);
  ASSERT_TRUE(fallback.detection.has_value());
  EXPECT_EQ(fallback.state, "selected_warming");

  pcl_object_detector::TemporalFilterStatus settling;
  settling.state = "settling";
  const auto blocked = selected_detection_for_pick_pose_publish(selected, settling);
  EXPECT_FALSE(blocked.detection.has_value());
  EXPECT_EQ(blocked.state, "selected_settling");

  const auto stable_detection = detection_at(0.21, 0.0, 0.01, 2.0 * M_PI / 180.0);
  pcl_object_detector::TemporalFilterStatus stable;
  stable.state = "stable";
  stable.detection = stable_detection;
  const auto stable_decision = selected_detection_for_pick_pose_publish(selected, stable);
  ASSERT_TRUE(stable_decision.detection.has_value());
  EXPECT_NEAR(stable_decision.detection->marker_center_m.x(), 0.21, 1e-9);
  EXPECT_EQ(stable_decision.state, "selected_stable");
}

TEST(PclStableLabelTracker, KeepsLabelsWhenCandidateOrderChanges)
{
  StableLabelTracker tracker(0.06);
  const auto first = tracker.label_detections(
    {detection_at(0.0, 0.0, 0.01), detection_at(0.2, 0.0, 0.01)},
    10);
  const auto second = tracker.label_detections(
    {detection_at(0.205, 0.0, 0.01), detection_at(0.0, 0.0, 0.01)},
    10);

  EXPECT_EQ(labels_for(first), std::vector<std::string>({"block_1", "block_2"}));
  EXPECT_EQ(labels_for(second), std::vector<std::string>({"block_2", "block_1"}));
  EXPECT_EQ(ranks_for(second), std::vector<int>({2, 1}));
}

TEST(PclStableLabelTracker, DoesNotReuseMissingBlockNumberForNewLocation)
{
  StableLabelTracker tracker(0.06);
  const auto first = tracker.label_detections({detection_at(0.0, 0.0, 0.01)}, 10);
  const auto missing = tracker.label_detections({}, 10);
  const auto second = tracker.label_detections({detection_at(0.2, 0.0, 0.01)}, 10);

  EXPECT_EQ(labels_for(first), std::vector<std::string>({"block_1"}));
  EXPECT_TRUE(missing.empty());
  EXPECT_EQ(labels_for(second), std::vector<std::string>({"block_2"}));
}

TEST(PclStableLabelTracker, ReconnectsMissingBlockNearPreviousCenter)
{
  StableLabelTracker tracker(0.06);
  const auto first = tracker.label_detections({detection_at(0.0, 0.0, 0.01)}, 10);
  const auto missing = tracker.label_detections({}, 10);
  const auto second = tracker.label_detections({detection_at(0.03, 0.0, 0.01)}, 10);

  EXPECT_EQ(labels_for(first), std::vector<std::string>({"block_1"}));
  EXPECT_TRUE(missing.empty());
  EXPECT_EQ(labels_for(second), std::vector<std::string>({"block_1"}));
}

TEST(PclBoxDetectorCore, OutputsTopSurfaceMinusOffsetPickZ)
{
  const double yaw = 25.0 * M_PI / 180.0;
  const auto cloud = rotated_box_points(0.40, -0.12, 0.01, 0.06, 0.04, 0.02, yaw);
  const auto result = detect_single_box(cloud, detector_config());

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  const auto & detection = *result.detection;
  EXPECT_EQ(result.reason, "ok");
  EXPECT_NEAR(detection.pick_position_m.x(), 0.40, 0.003);
  EXPECT_NEAR(detection.pick_position_m.y(), -0.12, 0.003);
  EXPECT_NEAR(detection.pick_position_m.z(), 0.010, 1e-6);
  EXPECT_FALSE(detection.support_snapped);
  EXPECT_NEAR(axis_delta(detection.long_axis_yaw_rad, yaw), 0.0, 3.0 * M_PI / 180.0);
  EXPECT_NEAR(
    std::abs(pcl_object_detector::normalize_angle(detection.yaw_rad - (yaw + M_PI / 2.0))),
    0.0,
    3.0 * M_PI / 180.0);
  EXPECT_EQ(detection.yaw_source, "pointcloud+pcl_obb");
  EXPECT_GT(detection.yaw_confidence, 0.0);
}

TEST(PclBoxDetectorCore, RadiusOutlierFilterRemovesSparseYawOutliers)
{
  const double yaw = 25.0 * M_PI / 180.0;
  auto cloud = rotated_box_points(0.40, -0.12, 0.0105, 0.06, 0.04, 0.02, yaw);
  append_sparse_yaw_outliers(cloud, 0.40, -0.12, 0.0105, yaw);

  auto config = support_snap_detector_config();
  config.yaw_estimation.outlier_filter.enabled = true;
  config.yaw_estimation.outlier_filter.radius_m = 0.006;
  config.yaw_estimation.outlier_filter.min_neighbors = 3;
  config.yaw_estimation.obb.enabled = true;
  const auto result = detect_single_box(cloud, config);

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  const auto & detection = *result.detection;
  EXPECT_NEAR(axis_delta(detection.long_axis_yaw_rad, yaw), 0.0, 4.0 * M_PI / 180.0);
  EXPECT_GE(detection.point_count, 30);
  EXPECT_EQ(detection.yaw_source, "pointcloud+pcl_obb");
}

TEST(PclBoxDetectorCore, PartialVisibilityRecoversSparseObservedBlock)
{
  const double yaw = 18.0 * M_PI / 180.0;
  const auto cloud = rotated_box_points(0.40, 0.12, 0.013, 0.029, 0.008, 0.006, yaw);

  auto full_config = detector_config();
  full_config.expected_box.partial_visibility.enabled = false;
  const auto full_result = detect_single_box(cloud, full_config);

  EXPECT_FALSE(full_result.detection.has_value());
  EXPECT_EQ(full_result.reason, "no cluster passed confidence/expected-box filters");

  auto partial_config = detector_config();
  partial_config.expected_box.partial_visibility.enabled = true;
  partial_config.expected_box.partial_visibility.min_cluster_points = 30;
  partial_config.expected_box.partial_visibility.min_observed_long_m = 0.025;
  partial_config.expected_box.partial_visibility.min_observed_short_m = 0.006;
  partial_config.expected_box.partial_visibility.min_planar_confidence = 0.20;
  const auto partial_result = detect_single_box(cloud, partial_config);

  ASSERT_TRUE(partial_result.detection.has_value()) << partial_result.reason;
  const auto & detection = *partial_result.detection;
  EXPECT_EQ(partial_result.reason, "ok");
  EXPECT_EQ(partial_result.candidate_count, 1);
  EXPECT_GE(detection.point_count, 30);
  EXPECT_NEAR(detection.pick_position_m.x(), 0.40, 0.004);
  EXPECT_NEAR(detection.pick_position_m.y(), 0.12, 0.004);
  EXPECT_NEAR(detection.pick_position_m.z(), 0.010, 1e-6);
  EXPECT_NEAR(detection.dimensions_m.x(), 0.060, 1e-9);
  EXPECT_NEAR(detection.dimensions_m.y(), 0.040, 1e-9);
  EXPECT_NEAR(detection.dimensions_m.z(), 0.020, 1e-9);
  EXPECT_NEAR(axis_delta(detection.long_axis_yaw_rad, yaw), 0.0, 4.0 * M_PI / 180.0);
}

TEST(PclBoxDetectorCore, RejectsTableOnlyCloud)
{
  pcl::PointCloud<pcl::PointXYZ> cloud;
  for (int ix = 0; ix < 20; ++ix) {
    for (int iy = 0; iy < 20; ++iy) {
      pcl::PointXYZ point;
      point.x = static_cast<float>(-0.2 + 0.4 * ix / 19.0);
      point.y = static_cast<float>(-0.2 + 0.4 * iy / 19.0);
      point.z = 0.0f;
      cloud.push_back(point);
    }
  }
  cloud.width = static_cast<std::uint32_t>(cloud.size());
  cloud.height = 1;
  cloud.is_dense = true;

  const auto result = detect_single_box(cloud, detector_config());

  EXPECT_FALSE(result.detection.has_value());
  EXPECT_EQ(result.reason, "no points inside ROI above table");
  EXPECT_EQ(result.roi_point_count, 0);
}

TEST(PclBoxDetectorCore, KeepsMultipleSortedCandidates)
{
  const double yaw = 10.0 * M_PI / 180.0;
  auto cloud = rotated_box_points(0.20, -0.12, 0.01, 0.06, 0.04, 0.02, yaw);
  const auto second = rotated_box_points(0.42, 0.10, 0.01, 0.06, 0.04, 0.02, yaw);
  cloud.insert(cloud.end(), second.begin(), second.end());
  cloud.width = static_cast<std::uint32_t>(cloud.size());

  const auto result = detect_single_box(cloud, detector_config());

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  EXPECT_EQ(result.reason, "ok");
  ASSERT_EQ(result.candidates.size(), 2u);
  EXPECT_EQ(result.candidate_count, 2);
  EXPECT_NEAR(result.candidates[0].pick_position_m.z(), 0.010, 1e-6);
  EXPECT_NEAR(result.candidates[1].pick_position_m.z(), 0.010, 1e-6);
}

TEST(PclBoxDetectorCore, SnapsTableSupportPickZAndMarkerCenter)
{
  const double yaw = 15.0 * M_PI / 180.0;
  const auto cloud = rotated_box_points(0.40, -0.12, 0.0105, 0.06, 0.04, 0.02, yaw);
  const auto result = detect_single_box(cloud, support_snap_detector_config());

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  const auto & detection = *result.detection;
  EXPECT_EQ(result.reason, "ok");
  EXPECT_NEAR(detection.pick_position_m.z(), 0.010, 1e-6);
  EXPECT_NEAR(detection.marker_center_m.z(), 0.010, 1e-6);
  EXPECT_TRUE(detection.support_snapped);
  EXPECT_NEAR(detection.support_height_m, 0.0, 1e-9);
}

TEST(PclBoxDetectorCore, SnapsJigSupportPickZAndMarkerCenter)
{
  const double yaw = 15.0 * M_PI / 180.0;
  const auto cloud = rotated_box_points(0.40, -0.12, 0.0255, 0.06, 0.04, 0.02, yaw);
  const auto result = detect_single_box(cloud, support_snap_detector_config());

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  const auto & detection = *result.detection;
  EXPECT_EQ(result.reason, "ok");
  EXPECT_NEAR(detection.pick_position_m.z(), 0.026, 1e-6);
  EXPECT_NEAR(detection.marker_center_m.z(), 0.026, 1e-6);
  EXPECT_TRUE(detection.support_snapped);
  EXPECT_NEAR(detection.support_height_m, 0.016, 1e-9);
}

TEST(PclBoxDetectorCore, UsesSupportBandForJigXYYaw)
{
  const double box_yaw = 25.0 * M_PI / 180.0;
  const double jig_yaw = -35.0 * M_PI / 180.0;
  const auto box = rotated_box_points(0.52, 0.08, 0.026, 0.06, 0.04, 0.02, box_yaw);
  const auto jig = rotated_box_points(0.52, 0.08, 0.008, 0.16, 0.03, 0.016, jig_yaw);
  const auto cloud = combined_cloud(box, jig);
  const auto result = detect_single_box(cloud, support_snap_detector_config());

  ASSERT_TRUE(result.detection.has_value()) << result.reason;
  const auto & detection = *result.detection;
  EXPECT_EQ(result.reason, "ok");
  EXPECT_NEAR(detection.pick_position_m.x(), 0.52, 0.003);
  EXPECT_NEAR(detection.pick_position_m.y(), 0.08, 0.003);
  EXPECT_NEAR(detection.pick_position_m.z(), 0.026, 1e-6);
  EXPECT_NEAR(detection.marker_center_m.z(), 0.026, 1e-6);
  EXPECT_TRUE(detection.support_snapped);
  EXPECT_NEAR(detection.support_height_m, 0.016, 1e-9);
  EXPECT_LT(detection.point_count, result.downsampled_point_count);
  EXPECT_NEAR(axis_delta(detection.long_axis_yaw_rad, box_yaw), 0.0, 4.0 * M_PI / 180.0);
}

TEST(PclBoxDetectorCore, RejectsTopZBetweenKnownSupportHeights)
{
  const double yaw = 15.0 * M_PI / 180.0;
  const auto cloud = rotated_box_points(0.40, -0.12, 0.018, 0.06, 0.04, 0.02, yaw);
  const auto result = detect_single_box(cloud, support_snap_detector_config());

  EXPECT_FALSE(result.detection.has_value());
  EXPECT_EQ(result.reason, "no cluster passed confidence/expected-box filters");
}
