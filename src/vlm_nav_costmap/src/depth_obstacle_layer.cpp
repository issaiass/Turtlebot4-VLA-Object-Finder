#include "vlm_nav_costmap/depth_obstacle_layer.hpp"

#include <cstring>
#include <stdexcept>
#include <vector>

#include "nav2_costmap_2d/cost_values.hpp"
#include "pluginlib/class_list_macros.hpp"
#include "sensor_msgs/image_encodings.hpp"
#include "tf2/LinearMath/Matrix3x3.h"
#include "tf2/LinearMath/Quaternion.h"
#include "tf2_ros/buffer.h"

namespace vlm_nav_costmap
{
namespace
{
constexpr int kWarnEveryMs = 10000;
}

void DepthObstacleLayer::onInitialize()
{
  auto node = node_.lock();
  if (!node) {
    throw std::runtime_error("DepthObstacleLayer: the costmap node is gone");
  }
  auto parameter = [&](const std::string & name, const auto & fallback) {
      declareParameter(name, rclcpp::ParameterValue(fallback));
      auto value = fallback;
      node->get_parameter(getFullName(name), value);
      return value;
    };
  enabled_ = parameter("enabled", true);
  clearable_ = parameter("clearable", true);
  const auto depth_topic = parameter("depth_topic", std::string("/camera/aligned_depth/image_raw"));
  const auto info_topic = parameter("camera_info_topic", std::string("/camera/color/camera_info"));
  rules_.min_obstacle_height = parameter("min_obstacle_height", rules_.min_obstacle_height);
  rules_.max_obstacle_height = parameter("max_obstacle_height", rules_.max_obstacle_height);
  rules_.floor_tolerance = parameter("floor_tolerance", rules_.floor_tolerance);
  rules_.min_range = parameter("min_range", rules_.min_range);
  rules_.max_range = parameter("max_range", rules_.max_range);
  rules_.min_obstacle_points = parameter("min_obstacle_points", rules_.min_obstacle_points);
  rules_.min_floor_points = parameter("min_floor_points", rules_.min_floor_points);
  rules_.pixel_step = parameter("pixel_step", rules_.pixel_step);
  stale_after_ = parameter("stale_after", stale_after_);

  default_value_ = nav2_costmap_2d::NO_INFORMATION;
  matchSize();
  current_ = true;  // a silent camera must not stop navigation: the lidar layer keeps working
  last_used_ = node->now();

  rclcpp::SubscriptionOptions options;
  options.callback_group = callback_group_;
  depth_sub_ = node->create_subscription<sensor_msgs::msg::Image>(
    depth_topic, rclcpp::SensorDataQoS(),
    [this](sensor_msgs::msg::Image::ConstSharedPtr message) {
      std::lock_guard<std::mutex> lock(mutex_);
      pending_ = message;
    }, options);
  info_sub_ = node->create_subscription<sensor_msgs::msg::CameraInfo>(
    info_topic, rclcpp::SensorDataQoS(),
    [this](sensor_msgs::msg::CameraInfo::ConstSharedPtr message) {
      std::lock_guard<std::mutex> lock(mutex_);
      info_ = message;
    }, options);
}

void DepthObstacleLayer::updateBounds(
  double robot_x, double robot_y, double /*robot_yaw*/, double * min_x, double * min_y, double * max_x,
  double * max_y)
{
  if (layered_costmap_->isRolling()) {
    updateOrigin(robot_x - getSizeInMetersX() / 2.0, robot_y - getSizeInMetersY() / 2.0);
  }
  if (!enabled_) {
    return;
  }
  useExtraBounds(min_x, min_y, max_x, max_y);
  integrate(min_x, min_y, max_x, max_y);
}

void DepthObstacleLayer::integrate(double * min_x, double * min_y, double * max_x, double * max_y)
{
  sensor_msgs::msg::Image::ConstSharedPtr image;
  sensor_msgs::msg::CameraInfo::ConstSharedPtr info;
  {
    std::lock_guard<std::mutex> lock(mutex_);
    image = pending_;
    info = info_;
  }
  const auto now = clock_->now();
  if ((now - last_used_).seconds() > stale_after_) {
    RCLCPP_WARN_THROTTLE(
      logger_, *clock_, kWarnEveryMs, "%s: no usable depth image for %.0f s; low obstacles are not being updated",
      name_.c_str(), (now - last_used_).seconds());
  }
  if (!image || !info) {
    return;
  }
  auto drop = [&]() {
      std::lock_guard<std::mutex> lock(mutex_);
      if (pending_ == image) {
        pending_.reset();
      }
    };
  const rclcpp::Time stamp(image->header.stamp, now.get_clock_type());
  if ((now - stamp).seconds() > stale_after_) {
    drop();
    return;
  }
  const std::size_t row = static_cast<std::size_t>(image->width) * sizeof(float);
  if (image->encoding != sensor_msgs::image_encodings::TYPE_32FC1 || image->is_bigendian != 0 ||
    image->width == 0 || image->height == 0 || image->step < row ||
    image->data.size() < static_cast<std::size_t>(image->step) * image->height ||
    info->width != image->width || info->height != image->height)
  {
    RCLCPP_WARN_THROTTLE(
      logger_, *clock_, kWarnEveryMs, "%s: depth image not usable (need 32FC1 matching the camera info)",
      name_.c_str());
    drop();
    return;
  }

  geometry_msgs::msg::TransformStamped transform;
  try {
    transform = tf_->lookupTransform(
      layered_costmap_->getGlobalFrameID(), image->header.frame_id, tf2_ros::fromRclcpp(stamp));
  } catch (const tf2::TransformException &) {
    return;  // the transform for this image may arrive before the next update; staleness ends the wait
  }

  std::vector<float> depth(static_cast<std::size_t>(image->width) * image->height);
  for (std::size_t v = 0; v < image->height; ++v) {
    std::memcpy(depth.data() + v * image->width, image->data.data() + v * image->step, row);
  }
  const auto & q = transform.transform.rotation;
  const tf2::Matrix3x3 m(tf2::Quaternion(q.x, q.y, q.z, q.w));
  CameraPose pose{
    {m[0][0], m[0][1], m[0][2], m[1][0], m[1][1], m[1][2], m[2][0], m[2][1], m[2][2]},
    // shifted by the layer origin, so the cells that come back are this costmap's own indices
    {transform.transform.translation.x - getOriginX(), transform.transform.translation.y - getOriginY(),
      transform.transform.translation.z}};
  Rules rules = rules_;
  rules.resolution = getResolution();
  try {
    const auto evidence = classify_depth(
      depth.data(), image->width, image->height, {info->k[0], info->k[4], info->k[2], info->k[5]}, pose, rules,
      marked_cells());
    apply(evidence.floor, nav2_costmap_2d::NO_INFORMATION, min_x, min_y, max_x, max_y);
    apply(evidence.obstacles, nav2_costmap_2d::LETHAL_OBSTACLE, min_x, min_y, max_x, max_y);
    last_used_ = now;
  } catch (const std::invalid_argument & error) {
    RCLCPP_WARN_THROTTLE(logger_, *clock_, kWarnEveryMs, "%s: %s", name_.c_str(), error.what());
  }
  drop();
}

std::vector<Cell> DepthObstacleLayer::marked_cells() const
{
  std::vector<Cell> marked;
  const unsigned int width = getSizeInCellsX();
  const unsigned char * costs = getCharMap();
  for (unsigned int index = 0; index < width * getSizeInCellsY(); ++index) {
    if (costs[index] == nav2_costmap_2d::LETHAL_OBSTACLE) {
      marked.push_back({static_cast<int>(index % width), static_cast<int>(index / width)});
    }
  }
  return marked;
}

void DepthObstacleLayer::apply(
  const std::vector<Cell> & cells, unsigned char cost, double * min_x, double * min_y, double * max_x,
  double * max_y)
{
  for (const auto & cell : cells) {
    if (cell.ix < 0 || cell.iy < 0 || cell.ix >= static_cast<int>(getSizeInCellsX()) ||
      cell.iy >= static_cast<int>(getSizeInCellsY()))
    {
      continue;
    }
    const auto mx = static_cast<unsigned int>(cell.ix);
    const auto my = static_cast<unsigned int>(cell.iy);
    if (getCost(mx, my) == cost) {
      continue;
    }
    setCost(mx, my, cost);
    double wx = 0.0, wy = 0.0;
    mapToWorld(mx, my, wx, wy);
    touch(wx, wy, min_x, min_y, max_x, max_y);
  }
}

void DepthObstacleLayer::updateCosts(
  nav2_costmap_2d::Costmap2D & master_grid, int min_i, int min_j, int max_i, int max_j)
{
  if (enabled_) {
    updateWithMax(master_grid, min_i, min_j, max_i, max_j);
  }
}

void DepthObstacleLayer::reset()
{
  // Nav2's recoveries clear whole costmaps, which resets every layer whatever isClearable() says. A layer that is
  // not clearable keeps its marks, and asks for the whole area again so they return to the cleared master map.
  if (clearable_) {
    resetMaps();
  } else {
    addExtraBounds(
      getOriginX(), getOriginY(), getOriginX() + getSizeInMetersX(), getOriginY() + getSizeInMetersY());
  }
  std::lock_guard<std::mutex> lock(mutex_);
  pending_.reset();
  current_ = true;
}

}  // namespace vlm_nav_costmap

PLUGINLIB_EXPORT_CLASS(vlm_nav_costmap::DepthObstacleLayer, nav2_costmap_2d::Layer)
