#include "pcl_object_detector/pcl_box_detector_core.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <utility>

#include <pcl/common/centroid.h>
#include <pcl/features/moment_of_inertia_estimation.h>
#include <pcl/filters/radius_outlier_removal.h>
#include <pcl/filters/voxel_grid.h>
#include <pcl/kdtree/kdtree.h>
#include <pcl/segmentation/extract_clusters.h>

namespace pcl_object_detector
{
namespace
{

using Cloud = pcl::PointCloud<pcl::PointXYZ>;

int effective_min_cluster_points(const DetectorConfig & config);
double effective_min_planar_confidence(const DetectorConfig & config);

bool is_finite(const pcl::PointXYZ & point)
{
  return std::isfinite(point.x) && std::isfinite(point.y) && std::isfinite(point.z);
}

struct PickTopZResolution
{
  double top_z = 0.0;
  bool support_snapped = false;
  double support_height_m = 0.0;
};

struct PlanarProjection
{
  Eigen::Vector2d long_axis = Eigen::Vector2d::UnitX();
  Eigen::Vector2d short_axis = Eigen::Vector2d::UnitY();
  double long_min = 0.0;
  double long_max = 0.0;
  double short_min = 0.0;
  double short_max = 0.0;
  double z_min = 0.0;
  double z_max = 0.0;
  Eigen::Vector3d dimensions = Eigen::Vector3d::Zero();
  Eigen::Vector2d center_xy = Eigen::Vector2d::Zero();
};

struct PcaYawEstimate
{
  double long_yaw = 0.0;
  double confidence = 0.0;
};

struct YawResolution
{
  double long_yaw = 0.0;
  double yaw_confidence = -1.0;
  std::string yaw_source = "pointcloud_pca";
};

Cloud::Ptr finite_points(const Cloud & input)
{
  auto output = std::make_shared<Cloud>();
  output->reserve(input.size());
  for (const auto & point : input.points) {
    if (is_finite(point)) {
      output->push_back(point);
    }
  }
  output->width = static_cast<std::uint32_t>(output->size());
  output->height = 1;
  output->is_dense = true;
  return output;
}

Cloud::Ptr filter_roi_and_table(const Cloud & input, const DetectorConfig & config)
{
  auto output = std::make_shared<Cloud>();
  output->reserve(input.size());
  const double min_table_z = config.table_height_m + config.table_clearance_m;
  for (const auto & point : input.points) {
    if (
      point.x >= config.roi.x.min && point.x <= config.roi.x.max &&
      point.y >= config.roi.y.min && point.y <= config.roi.y.max &&
      point.z >= config.roi.z.min && point.z <= config.roi.z.max &&
      point.z > min_table_z)
    {
      output->push_back(point);
    }
  }
  output->width = static_cast<std::uint32_t>(output->size());
  output->height = 1;
  output->is_dense = true;
  return output;
}

Cloud::Ptr voxel_downsample(const Cloud & input, double voxel_size_m)
{
  if (input.empty()) {
    return std::make_shared<Cloud>(input);
  }
  pcl::VoxelGrid<pcl::PointXYZ> voxel_grid;
  voxel_grid.setInputCloud(input.makeShared());
  voxel_grid.setLeafSize(
    static_cast<float>(voxel_size_m),
    static_cast<float>(voxel_size_m),
    static_cast<float>(voxel_size_m));
  auto output = std::make_shared<Cloud>();
  voxel_grid.filter(*output);
  return output;
}

std::vector<pcl::PointIndices> euclidean_clusters(const Cloud::Ptr & cloud, const DetectorConfig & config)
{
  std::vector<pcl::PointIndices> cluster_indices;
  if (cloud->empty()) {
    return cluster_indices;
  }

  auto tree = std::make_shared<pcl::search::KdTree<pcl::PointXYZ>>();
  tree->setInputCloud(cloud);

  pcl::EuclideanClusterExtraction<pcl::PointXYZ> extraction;
  extraction.setClusterTolerance(config.cluster_tolerance_m);
  extraction.setMinClusterSize(std::max(effective_min_cluster_points(config), 1));
  extraction.setMaxClusterSize(std::max(config.max_cluster_points, 1));
  extraction.setSearchMethod(tree);
  extraction.setInputCloud(cloud);
  extraction.extract(cluster_indices);
  return cluster_indices;
}

std::pair<double, double> expected_planar_dimensions(const ExpectedBoxConfig & expected)
{
  return {std::max(expected.length_m, expected.width_m), std::min(expected.length_m, expected.width_m)};
}

int effective_min_cluster_points(const DetectorConfig & config)
{
  if (!config.expected_box.enabled || !config.expected_box.partial_visibility.enabled) {
    return config.min_cluster_points;
  }
  return std::min(config.min_cluster_points, config.expected_box.partial_visibility.min_cluster_points);
}

double effective_min_planar_confidence(const DetectorConfig & config)
{
  if (!config.expected_box.enabled || !config.expected_box.partial_visibility.enabled) {
    return config.min_planar_confidence;
  }
  return std::min(config.min_planar_confidence, config.expected_box.partial_visibility.min_planar_confidence);
}

bool matches_expected_box(const Eigen::Vector3d & dimensions_m, const ExpectedBoxConfig & expected)
{
  const auto [expected_long, expected_short] = expected_planar_dimensions(expected);
  const double observed_long = dimensions_m.x();
  const double observed_short = dimensions_m.y();
  const double tolerance = expected.planar_tolerance_m;

  const bool full_observation =
    observed_long >= expected.min_observed_long_m &&
    observed_short >= expected.min_observed_short_m &&
    observed_long <= expected_long + tolerance &&
    observed_short <= expected_short + tolerance;
  if (full_observation) {
    return true;
  }

  const auto & partial = expected.partial_visibility;
  return partial.enabled &&
    observed_long >= partial.min_observed_long_m &&
    observed_short >= partial.min_observed_short_m &&
    observed_long <= expected_long + tolerance &&
    observed_short <= expected_short + tolerance;
}

double percentile(std::vector<double> values, double ratio)
{
  if (values.empty()) {
    return 0.0;
  }
  const double clamped = std::clamp(ratio, 0.0, 1.0);
  const std::size_t index = static_cast<std::size_t>(
    std::round(clamped * static_cast<double>(values.size() - 1)));
  std::nth_element(values.begin(), values.begin() + index, values.end());
  return values[index];
}

std::optional<PickTopZResolution> resolve_pick_top_z(
  double observed_top_z,
  const DetectorConfig & config)
{
  if (config.expected_box.enabled && !config.pick_z.support_heights_m.empty()) {
    double best_delta = std::numeric_limits<double>::infinity();
    double best_support_height = 0.0;
    double best_top_z = 0.0;
    for (const double support_height : config.pick_z.support_heights_m) {
      const double candidate_top_z =
        config.table_height_m + support_height + config.expected_box.height_m;
      const double delta = std::abs(observed_top_z - candidate_top_z);
      if (delta < best_delta) {
        best_delta = delta;
        best_support_height = support_height;
        best_top_z = candidate_top_z;
      }
    }
    if (best_delta > config.pick_z.support_snap_tolerance_m) {
      return std::nullopt;
    }
    return PickTopZResolution{best_top_z, true, best_support_height};
  }

  if (
    config.expected_box.enabled &&
    config.expected_box.use_known_height_for_pose &&
    config.pick_z.use_expected_box_top)
  {
    return PickTopZResolution{config.table_height_m + config.expected_box.height_m, false, 0.0};
  }
  return PickTopZResolution{observed_top_z, false, 0.0};
}

Cloud::Ptr analysis_points_for_support_band(
  const Cloud & input,
  const DetectorConfig & config,
  double support_height_m)
{
  if (!config.expected_box.enabled || config.pick_z.support_heights_m.empty()) {
    return std::make_shared<Cloud>(input);
  }

  const double min_z = config.table_height_m + support_height_m + config.table_clearance_m;
  const double max_z =
    config.table_height_m +
    support_height_m +
    config.expected_box.height_m +
    config.pick_z.support_snap_tolerance_m;

  auto output = std::make_shared<Cloud>();
  output->reserve(input.size());
  for (const auto & point : input.points) {
    if (point.z > min_z && point.z <= max_z) {
      output->push_back(point);
    }
  }
  output->width = static_cast<std::uint32_t>(output->size());
  output->height = 1;
  output->is_dense = true;
  return output;
}

Cloud::Ptr copy_cloud(const Cloud & input)
{
  return std::make_shared<Cloud>(input);
}

Cloud::Ptr yaw_filtered_analysis_points(const Cloud & input, const DetectorConfig & config)
{
  const auto & filter_config = config.yaw_estimation.outlier_filter;
  if (
    !filter_config.enabled ||
    filter_config.radius_m <= 0.0 ||
    filter_config.min_neighbors <= 0 ||
    input.size() <= static_cast<std::size_t>(filter_config.min_neighbors))
  {
    return copy_cloud(input);
  }

  pcl::RadiusOutlierRemoval<pcl::PointXYZ> filter;
  filter.setInputCloud(input.makeShared());
  filter.setRadiusSearch(filter_config.radius_m);
  filter.setMinNeighborsInRadius(filter_config.min_neighbors);

  auto output = std::make_shared<Cloud>();
  filter.filter(*output);

  const int min_points = std::max(effective_min_cluster_points(config), 3);
  if (static_cast<int>(output->size()) < min_points) {
    return copy_cloud(input);
  }
  return output;
}

Eigen::Vector2d canonical_axis(Eigen::Vector2d axis)
{
  if (axis.norm() <= 1e-12) {
    return Eigen::Vector2d::UnitX();
  }
  axis.normalize();
  if (axis.x() < 0.0 || (std::abs(axis.x()) < 1e-12 && axis.y() < 0.0)) {
    axis = -axis;
  }
  return axis;
}

Eigen::Vector2d axis_from_yaw(double yaw_rad)
{
  return canonical_axis(Eigen::Vector2d(std::cos(yaw_rad), std::sin(yaw_rad)));
}

PlanarProjection project_points_for_yaw(const Cloud & points, double long_yaw)
{
  PlanarProjection projection;
  projection.long_axis = axis_from_yaw(long_yaw);
  projection.short_axis = Eigen::Vector2d(-projection.long_axis.y(), projection.long_axis.x());
  projection.long_min = std::numeric_limits<double>::infinity();
  projection.long_max = -std::numeric_limits<double>::infinity();
  projection.short_min = std::numeric_limits<double>::infinity();
  projection.short_max = -std::numeric_limits<double>::infinity();
  projection.z_min = std::numeric_limits<double>::infinity();
  projection.z_max = -std::numeric_limits<double>::infinity();

  for (const auto & point : points.points) {
    const Eigen::Vector2d xy(point.x, point.y);
    const double long_value = xy.dot(projection.long_axis);
    const double short_value = xy.dot(projection.short_axis);
    projection.long_min = std::min(projection.long_min, long_value);
    projection.long_max = std::max(projection.long_max, long_value);
    projection.short_min = std::min(projection.short_min, short_value);
    projection.short_max = std::max(projection.short_max, short_value);
    projection.z_min = std::min(projection.z_min, static_cast<double>(point.z));
    projection.z_max = std::max(projection.z_max, static_cast<double>(point.z));
  }

  projection.dimensions = Eigen::Vector3d(
    std::max(projection.long_max - projection.long_min, 1e-6),
    std::max(projection.short_max - projection.short_min, 1e-6),
    std::max(projection.z_max - projection.z_min, 1e-6));
  projection.center_xy =
    projection.long_axis * ((projection.long_min + projection.long_max) * 0.5) +
    projection.short_axis * ((projection.short_min + projection.short_max) * 0.5);
  return projection;
}

double expected_planar_error(const Eigen::Vector3d & dimensions_m, const ExpectedBoxConfig & expected)
{
  if (!expected.enabled) {
    return 0.0;
  }
  const auto [expected_long, expected_short] = expected_planar_dimensions(expected);
  return
    std::abs(dimensions_m.x() - expected_long) / std::max(expected_long, 1e-6) +
    std::abs(dimensions_m.y() - expected_short) / std::max(expected_short, 1e-6);
}

std::optional<PcaYawEstimate> pca_yaw_estimate(const Cloud & points)
{
  if (points.size() < 3) {
    return std::nullopt;
  }

  Eigen::Vector2d mean = Eigen::Vector2d::Zero();
  for (const auto & point : points.points) {
    mean += Eigen::Vector2d(point.x, point.y);
  }
  mean /= static_cast<double>(points.size());

  Eigen::Matrix2d covariance = Eigen::Matrix2d::Zero();
  for (const auto & point : points.points) {
    const Eigen::Vector2d centered = Eigen::Vector2d(point.x, point.y) - mean;
    covariance += centered * centered.transpose();
  }
  covariance /= std::max(1.0, static_cast<double>(points.size() - 1));

  Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> solver(covariance);
  if (solver.info() != Eigen::Success) {
    return std::nullopt;
  }

  const auto eigenvalues = solver.eigenvalues();
  const auto eigenvectors = solver.eigenvectors();
  const double small_value = std::max(0.0, eigenvalues[0]);
  const double large_value = std::max(0.0, eigenvalues[1]);
  if (large_value <= 1e-12) {
    return std::nullopt;
  }

  const double confidence = (large_value - small_value) / large_value;
  const Eigen::Vector2d long_axis = canonical_axis(eigenvectors.col(1));
  return PcaYawEstimate{normalize_angle(std::atan2(long_axis.y(), long_axis.x())), confidence};
}

std::optional<double> obb_yaw_estimate(const Cloud & points)
{
  if (points.size() < 3) {
    return std::nullopt;
  }

  pcl::MomentOfInertiaEstimation<pcl::PointXYZ> estimator;
  estimator.setInputCloud(points.makeShared());
  estimator.compute();

  pcl::PointXYZ min_point;
  pcl::PointXYZ max_point;
  pcl::PointXYZ position;
  Eigen::Matrix3f rotation;
  estimator.getOBB(min_point, max_point, position, rotation);

  const Eigen::Vector3d extents(
    std::max(static_cast<double>(max_point.x - min_point.x), 0.0),
    std::max(static_cast<double>(max_point.y - min_point.y), 0.0),
    std::max(static_cast<double>(max_point.z - min_point.z), 0.0));

  int best_index = -1;
  double best_extent = -1.0;
  for (int index = 0; index < 3; ++index) {
    const Eigen::Vector3d axis = rotation.col(index).cast<double>();
    const double xy_norm = Eigen::Vector2d(axis.x(), axis.y()).norm();
    if (xy_norm < 0.5) {
      continue;
    }
    if (extents[index] > best_extent) {
      best_extent = extents[index];
      best_index = index;
    }
  }

  if (best_index < 0 || best_extent <= 1e-6) {
    return std::nullopt;
  }

  const Eigen::Vector3d raw_axis = rotation.col(best_index).cast<double>();
  const Eigen::Vector2d long_axis = canonical_axis(Eigen::Vector2d(raw_axis.x(), raw_axis.y()));
  return normalize_angle(std::atan2(long_axis.y(), long_axis.x()));
}

YawResolution resolve_long_axis_yaw(
  const Cloud & points,
  const PcaYawEstimate & pca,
  const DetectorConfig & config)
{
  if (!config.yaw_estimation.obb.enabled) {
    return YawResolution{pca.long_yaw, -1.0, "pointcloud_pca"};
  }

  const auto obb_yaw = obb_yaw_estimate(points);
  if (!obb_yaw) {
    return YawResolution{pca.long_yaw, -1.0, "pointcloud_pca"};
  }

  const double delta = axis_delta(pca.long_yaw, *obb_yaw);
  const double max_agreement = std::max(config.yaw_estimation.obb.max_agreement_rad, 1e-6);
  const double yaw_confidence = std::clamp(1.0 - delta / max_agreement, 0.0, 1.0);
  if (delta <= max_agreement) {
    return YawResolution{
      normalize_angle(0.5 * std::atan2(
        std::sin(2.0 * pca.long_yaw) + std::sin(2.0 * *obb_yaw),
        std::cos(2.0 * pca.long_yaw) + std::cos(2.0 * *obb_yaw))),
      yaw_confidence,
      "pointcloud+pcl_obb"};
  }

  const auto pca_projection = project_points_for_yaw(points, pca.long_yaw);
  const auto obb_projection = project_points_for_yaw(points, *obb_yaw);
  const double pca_error = expected_planar_error(pca_projection.dimensions, config.expected_box);
  const double obb_error = expected_planar_error(obb_projection.dimensions, config.expected_box);
  return YawResolution{
    obb_error < pca_error ? *obb_yaw : pca.long_yaw,
    yaw_confidence,
    "pointcloud+pcl_obb"};
}

std::optional<BoxDetection> analyze_cluster(const Cloud & points, const DetectorConfig & config)
{
  if (points.size() < 3) {
    return std::nullopt;
  }

  std::vector<double> raw_z_values;
  raw_z_values.reserve(points.size());
  for (const auto & point : points.points) {
    raw_z_values.push_back(point.z);
  }
  double top_z = percentile(raw_z_values, config.pick_z.top_percentile);
  const auto top_resolution = resolve_pick_top_z(top_z, config);
  if (!top_resolution) {
    return std::nullopt;
  }
  top_z = top_resolution->top_z;
  const double support_height_m = top_resolution->support_height_m;

  const auto analysis_points = analysis_points_for_support_band(points, config, support_height_m);
  if (analysis_points->size() < 3) {
    return std::nullopt;
  }
  if (
    !config.pick_z.support_heights_m.empty() &&
    static_cast<int>(analysis_points->size()) < effective_min_cluster_points(config))
  {
    return std::nullopt;
  }

  const auto yaw_points = yaw_filtered_analysis_points(*analysis_points, config);
  const auto pca = pca_yaw_estimate(*yaw_points);
  if (!pca) {
    return std::nullopt;
  }

  const double confidence = pca->confidence;
  if (confidence < effective_min_planar_confidence(config)) {
    return std::nullopt;
  }

  const auto yaw_resolution = resolve_long_axis_yaw(*yaw_points, *pca, config);
  const double long_yaw = yaw_resolution.long_yaw;
  const double pick_yaw = normalize_angle(long_yaw + M_PI / 2.0 + config.gripper_yaw_offset_rad);
  const auto projection = project_points_for_yaw(*analysis_points, long_yaw);
  Eigen::Vector3d dimensions = projection.dimensions;
  if (config.expected_box.enabled) {
    if (!matches_expected_box(dimensions, config.expected_box)) {
      return std::nullopt;
    }
    const auto [expected_long, expected_short] = expected_planar_dimensions(config.expected_box);
    dimensions = Eigen::Vector3d(expected_long, expected_short, config.expected_box.height_m);
  }

  const double pick_z = top_z - config.pick_z.top_offset_m;

  BoxDetection detection;
  detection.pick_position_m = Eigen::Vector3d(projection.center_xy.x(), projection.center_xy.y(), pick_z);
  detection.marker_center_m = Eigen::Vector3d(
    projection.center_xy.x(),
    projection.center_xy.y(),
    top_z - dimensions.z() * 0.5);
  detection.dimensions_m = dimensions;
  detection.yaw_rad = pick_yaw;
  detection.long_axis_yaw_rad = long_yaw;
  detection.confidence = confidence;
  detection.point_count = static_cast<int>(analysis_points->size());
  detection.support_snapped = top_resolution->support_snapped;
  detection.support_height_m = support_height_m;
  detection.yaw_source = yaw_resolution.yaw_source;
  detection.yaw_confidence = yaw_resolution.yaw_confidence;
  return detection;
}

std::string rejection_reason(const std::vector<pcl::PointIndices> & clusters, const DetectorConfig & config)
{
  if (clusters.empty()) {
    return "no clusters";
  }
  int max_size = 0;
  int min_size = std::numeric_limits<int>::max();
  for (const auto & cluster : clusters) {
    const int size = static_cast<int>(cluster.indices.size());
    max_size = std::max(max_size, size);
    min_size = std::min(min_size, size);
  }
  if (max_size < effective_min_cluster_points(config)) {
    return "no cluster reached min_cluster_points";
  }
  if (min_size > config.max_cluster_points) {
    return "all clusters exceeded max_cluster_points";
  }
  if (config.expected_box.enabled) {
    return "no cluster passed confidence/expected-box filters";
  }
  return "no cluster passed size/confidence filters";
}

}  // namespace

double normalize_angle(double angle_rad)
{
  double normalized = std::fmod(angle_rad + M_PI, 2.0 * M_PI);
  if (normalized < 0.0) {
    normalized += 2.0 * M_PI;
  }
  return normalized - M_PI;
}

double axis_delta(double a_rad, double b_rad)
{
  return std::min({
    std::abs(normalize_angle(a_rad - b_rad)),
    std::abs(normalize_angle(a_rad - b_rad + M_PI)),
    std::abs(normalize_angle(a_rad - b_rad - M_PI)),
  });
}

namespace
{

double signed_axis_delta(double target_rad, double reference_rad)
{
  return 0.5 * normalize_angle(2.0 * (target_rad - reference_rad));
}

double pick_yaw_offset(const BoxDetection & detection)
{
  return normalize_angle(detection.yaw_rad - detection.long_axis_yaw_rad - M_PI / 2.0);
}

double circular_mean(const std::vector<double> & angles_rad)
{
  if (angles_rad.empty()) {
    return 0.0;
  }
  double sin_sum = 0.0;
  double cos_sum = 0.0;
  for (const double angle : angles_rad) {
    sin_sum += std::sin(angle);
    cos_sum += std::cos(angle);
  }
  return normalize_angle(std::atan2(sin_sum, cos_sum));
}

double axis_angle_mean(const std::vector<double> & angles_rad)
{
  if (angles_rad.empty()) {
    return 0.0;
  }
  double sin_sum = 0.0;
  double cos_sum = 0.0;
  for (const double angle : angles_rad) {
    sin_sum += std::sin(angle * 2.0);
    cos_sum += std::cos(angle * 2.0);
  }
  return normalize_angle(0.5 * std::atan2(sin_sum, cos_sum));
}

Eigen::Vector3d average_vector(
  const std::vector<BoxDetection> & detections,
  Eigen::Vector3d BoxDetection::* member)
{
  Eigen::Vector3d result = Eigen::Vector3d::Zero();
  for (const auto & detection : detections) {
    result += (detection.*member);
  }
  return result / static_cast<double>(detections.size());
}

double center_distance(const BoxDetection & left, const BoxDetection & right)
{
  return (left.marker_center_m - right.marker_center_m).norm();
}

double max_center_spread(const std::vector<BoxDetection> & detections)
{
  double max_spread = 0.0;
  for (std::size_t left = 0; left < detections.size(); ++left) {
    for (std::size_t right = left + 1; right < detections.size(); ++right) {
      max_spread = std::max(max_spread, center_distance(detections[left], detections[right]));
    }
  }
  return max_spread;
}

double max_axis_spread(const std::vector<BoxDetection> & detections)
{
  double max_spread = 0.0;
  for (std::size_t left = 0; left < detections.size(); ++left) {
    for (std::size_t right = left + 1; right < detections.size(); ++right) {
      max_spread = std::max(
        max_spread,
        std::abs(signed_axis_delta(
          detections[left].long_axis_yaw_rad,
          detections[right].long_axis_yaw_rad)));
    }
  }
  return max_spread;
}

Eigen::Vector3d blend_vector(
  const Eigen::Vector3d & base,
  const Eigen::Vector3d & target,
  double alpha)
{
  return base + (target - base) * alpha;
}

BoxDetection with_pose(
  const BoxDetection & detection,
  const Eigen::Vector3d & marker_center_m,
  const Eigen::Vector3d & pick_position_m,
  double long_axis_yaw_rad)
{
  BoxDetection output = detection;
  const double yaw = normalize_angle(long_axis_yaw_rad + M_PI / 2.0 + pick_yaw_offset(detection));
  output.marker_center_m = marker_center_m;
  output.pick_position_m = pick_position_m;
  output.long_axis_yaw_rad = long_axis_yaw_rad;
  output.yaw_rad = yaw;
  return output;
}

std::vector<BoxDetection> history_detections(
  const std::deque<std::pair<double, BoxDetection>> & history)
{
  std::vector<BoxDetection> detections;
  detections.reserve(history.size());
  for (const auto & item : history) {
    detections.push_back(item.second);
  }
  return detections;
}

std::string delta_reason(
  const std::string & prefix,
  double position_delta,
  double yaw_delta)
{
  std::ostringstream stream;
  stream << prefix << "; position_delta=" << position_delta << "m yaw_delta=" << yaw_delta << "rad";
  return stream.str();
}

}  // namespace

BoxDetection average_detections(const std::vector<BoxDetection> & detections)
{
  if (detections.empty()) {
    throw std::invalid_argument("detections must not be empty.");
  }

  std::vector<double> long_yaws;
  std::vector<double> pick_yaw_offsets;
  long_yaws.reserve(detections.size());
  pick_yaw_offsets.reserve(detections.size());
  double confidence_sum = 0.0;
  double yaw_confidence_sum = 0.0;
  int yaw_confidence_count = 0;
  double point_count_sum = 0.0;
  bool support_snapped = true;
  double min_support_height = std::numeric_limits<double>::infinity();
  double max_support_height = -std::numeric_limits<double>::infinity();
  double support_height_sum = 0.0;
  for (const auto & detection : detections) {
    long_yaws.push_back(detection.long_axis_yaw_rad);
    pick_yaw_offsets.push_back(pick_yaw_offset(detection));
    confidence_sum += detection.confidence;
    if (detection.yaw_confidence >= 0.0) {
      yaw_confidence_sum += detection.yaw_confidence;
      ++yaw_confidence_count;
    }
    point_count_sum += static_cast<double>(detection.point_count);
    support_snapped = support_snapped && detection.support_snapped;
    min_support_height = std::min(min_support_height, detection.support_height_m);
    max_support_height = std::max(max_support_height, detection.support_height_m);
    support_height_sum += detection.support_height_m;
  }
  support_snapped = support_snapped && (max_support_height - min_support_height <= 1e-6);

  const double long_yaw = axis_angle_mean(long_yaws);
  const double yaw = normalize_angle(long_yaw + M_PI / 2.0 + circular_mean(pick_yaw_offsets));

  BoxDetection detection;
  detection.pick_position_m = average_vector(detections, &BoxDetection::pick_position_m);
  detection.marker_center_m = average_vector(detections, &BoxDetection::marker_center_m);
  detection.dimensions_m = average_vector(detections, &BoxDetection::dimensions_m);
  detection.yaw_rad = yaw;
  detection.long_axis_yaw_rad = long_yaw;
  detection.confidence = confidence_sum / static_cast<double>(detections.size());
  detection.point_count = static_cast<int>(std::round(point_count_sum / static_cast<double>(detections.size())));
  detection.support_snapped = support_snapped;
  detection.support_height_m =
    support_snapped ? support_height_sum / static_cast<double>(detections.size()) : 0.0;
  detection.yaw_source = "temporal_average";
  detection.yaw_confidence =
    yaw_confidence_count > 0 ? yaw_confidence_sum / static_cast<double>(yaw_confidence_count) : -1.0;
  return detection;
}

PickPosePublishDecision selected_detection_for_pick_pose_publish(
  const BoxDetection & selected,
  const TemporalFilterStatus & temporal_status)
{
  const std::string state = "selected_" + temporal_status.state;
  if (temporal_status.detection) {
    return PickPosePublishDecision{temporal_status.detection, state};
  }
  if (temporal_status.allow_raw_fallback) {
    return PickPosePublishDecision{selected, state};
  }
  return PickPosePublishDecision{std::nullopt, state};
}

TemporalBoxFilter::TemporalBoxFilter(TemporalFilterConfig config)
: config_(std::move(config))
{
}

TemporalFilterStatus TemporalBoxFilter::update(
  const std::optional<BoxDetection> & detection,
  double now_sec)
{
  if (!config_.enabled) {
    return TemporalFilterStatus{
      detection,
      "raw",
      detection ? 1 : 0,
      "temporal filter disabled",
      false};
  }
  if (config_.static_pose.enabled) {
    return update_static_pose(detection, now_sec);
  }
  return update_rolling(detection, now_sec);
}

TemporalFilterStatus TemporalBoxFilter::update(
  const BoxDetection & detection,
  double now_sec)
{
  return update(std::optional<BoxDetection>(detection), now_sec);
}

TemporalFilterStatus TemporalBoxFilter::update_rolling(
  const std::optional<BoxDetection> & detection,
  double now_sec)
{
  if (!detection) {
    prune(now_sec);
    if (last_stable_ && now_sec - last_stable_time_sec_ <= config_.hold_last_sec) {
      return TemporalFilterStatus{
        last_stable_,
        "held",
        static_cast<int>(history_.size()),
        "holding last stable detection during short miss",
        false};
    }
    return TemporalFilterStatus{
      std::nullopt,
      "miss",
      static_cast<int>(history_.size()),
      "no raw detection",
      false};
  }

  if (last_stable_ && center_distance(*detection, *last_stable_) > config_.max_position_jump_m) {
    history_.clear();
    last_stable_.reset();
    last_stable_time_sec_ = 0.0;
  }

  history_.push_back({now_sec, *detection});
  prune(now_sec);
  if (static_cast<int>(history_.size()) < config_.min_detections) {
    return TemporalFilterStatus{
      std::nullopt,
      "warming",
      static_cast<int>(history_.size()),
      "waiting for stable detections",
      true};
  }

  last_stable_ = average_detections(history_detections(history_));
  last_stable_time_sec_ = now_sec;
  return TemporalFilterStatus{
    last_stable_,
    "stable",
    static_cast<int>(history_.size()),
    "temporal average",
    false};
}

TemporalFilterStatus TemporalBoxFilter::update_static_pose(
  const std::optional<BoxDetection> & detection,
  double now_sec)
{
  if (!detection) {
    prune_static(now_sec);
    return static_miss_status(now_sec, "no raw detection", "miss");
  }
  if (!last_stable_) {
    return update_static_before_lock(*detection, now_sec);
  }
  return update_static_after_lock(*detection, now_sec);
}

TemporalFilterStatus TemporalBoxFilter::update_static_before_lock(
  const BoxDetection & detection,
  double now_sec)
{
  history_.push_back({now_sec, detection});
  prune_static(now_sec);
  const auto samples = history_detections(history_);
  if (static_cast<int>(samples.size()) < config_.static_pose.settle_min_detections) {
    return TemporalFilterStatus{
      std::nullopt,
      "warming",
      static_cast<int>(samples.size()),
      "waiting for static pose detections",
      false};
  }

  const double center_spread = max_center_spread(samples);
  const double yaw_spread = max_axis_spread(samples);
  if (
    center_spread > config_.static_pose.settle_position_tolerance_m ||
    yaw_spread > config_.static_pose.settle_yaw_tolerance_rad)
  {
    std::ostringstream reason;
    reason << "waiting for static pose settle; center_spread=" << center_spread <<
      "m yaw_spread=" << yaw_spread << "rad";
    return TemporalFilterStatus{
      std::nullopt,
      "settling",
      static_cast<int>(samples.size()),
      reason.str(),
      false};
  }

  last_stable_ = average_detections(samples);
  last_stable_time_sec_ = now_sec;
  return TemporalFilterStatus{
    last_stable_,
    "stable",
    static_cast<int>(samples.size()),
    "static pose locked",
    false};
}

TemporalFilterStatus TemporalBoxFilter::update_static_after_lock(
  const BoxDetection & detection,
  double now_sec)
{
  const double position_delta = center_distance(detection, *last_stable_);
  const double yaw_delta = std::abs(signed_axis_delta(
      detection.long_axis_yaw_rad,
      last_stable_->long_axis_yaw_rad));
  if (
    position_delta > config_.static_pose.position_tolerance_m ||
    yaw_delta > config_.static_pose.yaw_tolerance_rad)
  {
    return static_miss_status(
      now_sec,
      delta_reason("raw detection outside static pose tolerance", position_delta, yaw_delta),
      "outlier");
  }

  last_stable_time_sec_ = now_sec;
  const auto refined = refine_static_pose(detection, position_delta, yaw_delta);
  if (refined) {
    last_stable_ = refined;
    return TemporalFilterStatus{
      last_stable_,
      "stable",
      static_cast<int>(history_.size()),
      "static pose locked + refinement ema",
      false};
  }
  return TemporalFilterStatus{
    last_stable_,
    "stable",
    static_cast<int>(history_.size()),
    "static pose locked",
    false};
}

TemporalFilterStatus TemporalBoxFilter::static_miss_status(
  double now_sec,
  const std::string & reason,
  const std::string & state) const
{
  if (last_stable_ && now_sec - last_stable_time_sec_ <= config_.hold_last_sec) {
    return TemporalFilterStatus{
      last_stable_,
      "held",
      static_cast<int>(history_.size()),
      "holding static pose during short " + state + "; " + reason,
      false};
  }
  return TemporalFilterStatus{
    std::nullopt,
    state,
    static_cast<int>(history_.size()),
    reason,
    false};
}

std::optional<BoxDetection> TemporalBoxFilter::refine_static_pose(
  const BoxDetection & detection,
  double position_delta,
  double yaw_delta) const
{
  const auto & refinement = config_.static_pose.refinement;
  if (!refinement.enabled || !last_stable_) {
    return std::nullopt;
  }
  if (
    position_delta > refinement.position_tolerance_m ||
    yaw_delta > refinement.yaw_tolerance_rad)
  {
    return std::nullopt;
  }

  const double alpha = refinement.ema_alpha;
  const double long_yaw = normalize_angle(
    last_stable_->long_axis_yaw_rad +
    signed_axis_delta(detection.long_axis_yaw_rad, last_stable_->long_axis_yaw_rad) * alpha);
  return with_pose(
    *last_stable_,
    blend_vector(last_stable_->marker_center_m, detection.marker_center_m, alpha),
    blend_vector(last_stable_->pick_position_m, detection.pick_position_m, alpha),
    long_yaw);
}

void TemporalBoxFilter::prune(double now_sec)
{
  const double cutoff_sec = now_sec - config_.window_sec;
  while (!history_.empty() && history_.front().first < cutoff_sec) {
    history_.pop_front();
  }
}

void TemporalBoxFilter::prune_static(double now_sec)
{
  const double cutoff_sec = now_sec - config_.static_pose.settle_window_sec;
  while (!history_.empty() && history_.front().first < cutoff_sec) {
    history_.pop_front();
  }
}

StableLabelTracker::StableLabelTracker(double max_tracking_distance_m)
: max_tracking_distance_m_(max_tracking_distance_m)
{
  if (max_tracking_distance_m_ <= 0.0) {
    throw std::invalid_argument("max_tracking_distance_m must be positive.");
  }
}

std::vector<LabeledBoxDetection> StableLabelTracker::label_detections(
  const std::vector<BoxDetection> & detections,
  int max_count)
{
  if (max_count <= 0) {
    throw std::invalid_argument("max_count must be positive.");
  }

  ++frame_index_;
  const int count = std::min<int>(static_cast<int>(detections.size()), max_count);
  if (count == 0) {
    return {};
  }

  struct CandidatePair
  {
    double distance = 0.0;
    int rank = 0;
    int candidate_index = 0;
  };

  std::vector<CandidatePair> pairs;
  for (int candidate_index = 0; candidate_index < count; ++candidate_index) {
    for (const auto & track : tracks_) {
      const double distance =
        (track.center_m - detections[static_cast<std::size_t>(candidate_index)].marker_center_m).norm();
      if (distance <= max_tracking_distance_m_) {
        pairs.push_back(CandidatePair{distance, track.rank, candidate_index});
      }
    }
  }
  std::sort(
    pairs.begin(), pairs.end(),
    [](const CandidatePair & left, const CandidatePair & right) {
      if (left.distance != right.distance) {
        return left.distance < right.distance;
      }
      if (left.rank != right.rank) {
        return left.rank < right.rank;
      }
      return left.candidate_index < right.candidate_index;
    });

  std::vector<int> assignments(static_cast<std::size_t>(count), 0);
  std::vector<int> used_ranks;
  for (const auto & pair : pairs) {
    auto & assignment = assignments[static_cast<std::size_t>(pair.candidate_index)];
    if (assignment != 0) {
      continue;
    }
    if (std::find(used_ranks.begin(), used_ranks.end(), pair.rank) != used_ranks.end()) {
      continue;
    }
    assignment = pair.rank;
    used_ranks.push_back(pair.rank);
  }

  for (int candidate_index = 0; candidate_index < count; ++candidate_index) {
    auto & assignment = assignments[static_cast<std::size_t>(candidate_index)];
    if (assignment == 0) {
      assignment = next_rank_;
      ++next_rank_;
    }
    const auto center = detections[static_cast<std::size_t>(candidate_index)].marker_center_m;
    auto track = std::find_if(
      tracks_.begin(), tracks_.end(),
      [&](const Track & item) { return item.rank == assignment; });
    if (track == tracks_.end()) {
      tracks_.push_back(Track{assignment, center, frame_index_});
    } else {
      track->center_m = center;
      track->last_seen_frame = frame_index_;
    }
  }

  std::vector<LabeledBoxDetection> labeled;
  labeled.reserve(static_cast<std::size_t>(count));
  for (int candidate_index = 0; candidate_index < count; ++candidate_index) {
    const int rank = assignments[static_cast<std::size_t>(candidate_index)];
    LabeledBoxDetection item;
    item.rank = rank;
    item.label = "block_" + std::to_string(rank);
    item.detection = detections[static_cast<std::size_t>(candidate_index)];
    labeled.push_back(item);
  }
  return labeled;
}

DetectionResult detect_single_box(const Cloud & cloud, const DetectorConfig & config)
{
  DetectionResult result;
  result.input_point_count = static_cast<int>(cloud.size());

  const auto finite = finite_points(cloud);
  result.finite_point_count = static_cast<int>(finite->size());
  const auto roi = filter_roi_and_table(*finite, config);
  result.roi_point_count = static_cast<int>(roi->size());
  const auto downsampled = voxel_downsample(*roi, config.voxel_size_m);
  result.downsampled_point_count = static_cast<int>(downsampled->size());
  const auto clusters = euclidean_clusters(downsampled, config);
  result.cluster_count = static_cast<int>(clusters.size());

  std::vector<BoxDetection> candidates;
  for (const auto & cluster : clusters) {
    Cloud cluster_cloud;
    cluster_cloud.reserve(cluster.indices.size());
    for (const int index : cluster.indices) {
      cluster_cloud.push_back((*downsampled)[static_cast<std::size_t>(index)]);
    }
    cluster_cloud.width = static_cast<std::uint32_t>(cluster_cloud.size());
    cluster_cloud.height = 1;
    cluster_cloud.is_dense = true;
    auto detection = analyze_cluster(cluster_cloud, config);
    if (detection) {
      candidates.push_back(*detection);
    }
  }
  result.candidate_count = static_cast<int>(candidates.size());

  if (!candidates.empty()) {
    std::sort(
      candidates.begin(), candidates.end(),
      [](const BoxDetection & left, const BoxDetection & right) {
        const double left_score = left.confidence * static_cast<double>(left.point_count);
        const double right_score = right.confidence * static_cast<double>(right.point_count);
        if (left_score == right_score) {
          return left.point_count > right.point_count;
        }
        return left_score > right_score;
      });
    result.candidates = candidates;
    result.detection = candidates.front();
    result.reason = "ok";
    return result;
  }

  if (result.finite_point_count == 0) {
    result.reason = "no finite xyz points";
  } else if (result.roi_point_count == 0) {
    result.reason = "no points inside ROI above table";
  } else if (result.downsampled_point_count == 0) {
    result.reason = "no points after voxel downsample";
  } else {
    result.reason = rejection_reason(clusters, config);
  }
  return result;
}

}  // namespace pcl_object_detector
