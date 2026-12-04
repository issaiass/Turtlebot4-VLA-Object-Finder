// Nav2 costmap layer for obstacles below the lidar plane, seen by the depth camera (docs/depth_layer_design.md).
// It only ever adds lethal cells: every other cell of this layer is "no opinion", so it cannot remove what the
// lidar or the map reports. Marked cells are kept until the camera sees bare floor there.
#ifndef VLM_NAV_COSTMAP__DEPTH_OBSTACLE_LAYER_HPP_
#define VLM_NAV_COSTMAP__DEPTH_OBSTACLE_LAYER_HPP_

#include <mutex>
#include <string>
#include <vector>

#include "nav2_costmap_2d/costmap_layer.hpp"
#include "nav2_costmap_2d/layered_costmap.hpp"
#include "sensor_msgs/msg/camera_info.hpp"
#include "sensor_msgs/msg/image.hpp"
#include "vlm_nav_costmap/depth_projection.hpp"

namespace vlm_nav_costmap
{

class DepthObstacleLayer : public nav2_costmap_2d::CostmapLayer
{
public:
  void onInitialize() override;
  void updateBounds(
    double robot_x, double robot_y, double robot_yaw, double * min_x, double * min_y, double * max_x,
    double * max_y) override;
  void updateCosts(nav2_costmap_2d::Costmap2D & master_grid, int min_i, int min_j, int max_i, int max_j) override;
  void reset() override;
  bool isClearable() override {return clearable_;}

private:
  void integrate(double * min_x, double * min_y, double * max_x, double * max_y);
  std::vector<Cell> marked_cells() const;
  void apply(
    const std::vector<Cell> & cells, unsigned char cost, double * min_x, double * min_y, double * max_x,
    double * max_y);

  Rules rules_;
  double stale_after_ = 2.0;
  bool clearable_ = true;

  rclcpp::Subscription<sensor_msgs::msg::Image>::SharedPtr depth_sub_;
  rclcpp::Subscription<sensor_msgs::msg::CameraInfo>::SharedPtr info_sub_;

  std::mutex mutex_;  // guards the two messages below: they arrive on another thread
  sensor_msgs::msg::Image::ConstSharedPtr pending_;
  sensor_msgs::msg::CameraInfo::ConstSharedPtr info_;

  rclcpp::Time last_used_;  // when an image last went into the layer
};

}  // namespace vlm_nav_costmap

#endif  // VLM_NAV_COSTMAP__DEPTH_OBSTACLE_LAYER_HPP_
