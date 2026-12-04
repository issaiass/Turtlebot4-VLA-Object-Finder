// The plugin as Nav2 uses it: loaded by name through pluginlib into a layered costmap, fed real messages.
#include <gtest/gtest.h>

#include <chrono>
#include <cstring>
#include <limits>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "geometry_msgs/msg/transform_stamped.hpp"
#include "nav2_costmap_2d/cost_values.hpp"
#include "nav2_costmap_2d/layer.hpp"
#include "nav2_costmap_2d/layered_costmap.hpp"
#include "nav2_util/lifecycle_node.hpp"
#include "pluginlib/class_loader.hpp"
#include "rclcpp/rclcpp.hpp"
#include "sensor_msgs/msg/camera_info.hpp"
#include "sensor_msgs/msg/image.hpp"
#include "tf2_ros/buffer.h"

#include "render_scene.hpp"

using namespace std::chrono_literals;

namespace
{

const scene::Disc kBase{1.2, 0.0, 0.32, 0.08};  // like the orange cone's base

class Layered : public ::testing::Test
{
protected:
  void start(bool rolling = false, bool enabled = true, bool clearable = true)
  {
    rclcpp::NodeOptions options;
    options.parameter_overrides({{"depth.enabled", enabled}, {"depth.depth_topic", "test_depth"},
        {"depth.camera_info_topic", "test_info"}, {"depth.clearable", clearable}});
    node_ = std::make_shared<nav2_util::LifecycleNode>("depth_layer_test", "", options);
    tf_ = std::make_unique<tf2_ros::Buffer>(node_->get_clock());
    send_transform();
    costmap_ = std::make_unique<nav2_costmap_2d::LayeredCostmap>("map", rolling, true);
    layer_ = loader_.createSharedInstance("vlm_nav_costmap::DepthObstacleLayer");
    layer_->initialize(costmap_.get(), "depth", tf_.get(), node_, nullptr);
    costmap_->addPlugin(layer_);
    costmap_->resizeMap(120, 120, 0.05, -3.0, -3.0);
    images_ = node_->create_publisher<sensor_msgs::msg::Image>("test_depth", rclcpp::SensorDataQoS());
    infos_ = node_->create_publisher<sensor_msgs::msg::CameraInfo>("test_info", rclcpp::SensorDataQoS());
    images_->on_activate();
    infos_->on_activate();
    executor_.add_node(node_->get_node_base_interface());
  }

  void TearDown() override
  {
    if (node_) {
      executor_.remove_node(node_->get_node_base_interface());
    }
    costmap_.reset();
    layer_.reset();
  }

  void send_transform()
  {
    geometry_msgs::msg::TransformStamped t;
    t.header.frame_id = "map";
    t.child_frame_id = "camera_optical";
    t.transform.translation.x = -0.06;
    t.transform.translation.z = 0.244;
    t.transform.rotation.x = -0.5;
    t.transform.rotation.y = 0.5;
    t.transform.rotation.z = -0.5;
    t.transform.rotation.w = 0.5;
    tf_->setTransform(t, "test", true);
  }

  /// Publish one image and its camera info, let them arrive, and update the costmap once.
  void show(const std::vector<float> & depth, double age_s = 0.0, double robot_x = 0.0)
  {
    sensor_msgs::msg::CameraInfo info;
    info.width = scene::kWidth;
    info.height = scene::kHeight;
    info.k = {scene::kCamera.fx, 0.0, scene::kCamera.cx, 0.0, scene::kCamera.fy, scene::kCamera.cy, 0.0, 0.0, 1.0};
    sensor_msgs::msg::Image image;
    image.header.frame_id = "camera_optical";
    image.header.stamp = node_->now() - rclcpp::Duration::from_seconds(age_s);
    image.width = scene::kWidth;
    image.height = scene::kHeight;
    image.encoding = "32FC1";
    image.step = scene::kWidth * sizeof(float);
    image.data.resize(depth.size() * sizeof(float));
    std::memcpy(image.data.data(), depth.data(), image.data.size());
    for (int i = 0; i < 20; ++i) {  // discovery takes a moment
      infos_->publish(info);
      images_->publish(image);
      std::this_thread::sleep_for(10ms);
      executor_.spin_some();
    }
    costmap_->updateMap(robot_x, 0.0, 0.0);
  }

  unsigned char cost_at(double x, double y)
  {
    unsigned int mx = 0, my = 0;
    EXPECT_TRUE(costmap_->getCostmap()->worldToMap(x, y, mx, my));
    return costmap_->getCostmap()->getCost(mx, my);
  }

  std::vector<float> with_base() {return scene::render(scene::camera_pose(), {kBase});}
  std::vector<float> floor_only() {return scene::render(scene::camera_pose(), {});}
  std::vector<float> blind()
  {
    return std::vector<float>(scene::kWidth * scene::kHeight, std::numeric_limits<float>::quiet_NaN());
  }

  pluginlib::ClassLoader<nav2_costmap_2d::Layer> loader_{"nav2_costmap_2d", "nav2_costmap_2d::Layer"};
  nav2_util::LifecycleNode::SharedPtr node_;
  std::unique_ptr<tf2_ros::Buffer> tf_;
  std::unique_ptr<nav2_costmap_2d::LayeredCostmap> costmap_;
  std::shared_ptr<nav2_costmap_2d::Layer> layer_;
  rclcpp_lifecycle::LifecyclePublisher<sensor_msgs::msg::Image>::SharedPtr images_;
  rclcpp_lifecycle::LifecyclePublisher<sensor_msgs::msg::CameraInfo>::SharedPtr infos_;
  rclcpp::executors::SingleThreadedExecutor executor_;
};

constexpr double kFrontEdge = 0.93;  // just inside the base's near side

TEST_F(Layered, MarksTheLowBaseAndLeavesEverythingElseUnknown)
{
  start();
  show(with_base());
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::LETHAL_OBSTACLE);
  EXPECT_EQ(cost_at(0.6, 0.0), nav2_costmap_2d::NO_INFORMATION);  // seen floor is not declared free
  EXPECT_EQ(cost_at(-1.0, 0.0), nav2_costmap_2d::NO_INFORMATION);
}

TEST_F(Layered, KeepsTheBaseWhenItIsNoLongerSeenAndClearsItWhenTheFloorIs)
{
  start();
  show(with_base());
  show(blind());
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::LETHAL_OBSTACLE);
  show(floor_only());
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::NO_INFORMATION);
}

TEST_F(Layered, IgnoresAnOldImage)
{
  start();
  show(with_base(), 30.0);
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::NO_INFORMATION);
  EXPECT_TRUE(layer_->isCurrent());  // a silent camera must not hold up navigation
}

TEST_F(Layered, SwitchedOffMarksNothing)
{
  start(false, false);
  show(with_base());
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::NO_INFORMATION);
}

TEST_F(Layered, ClearingTheCostmapForgetsTheMarks)
{
  start();
  show(with_base());
  costmap_->getPlugins()->front()->reset();
  show(blind());
  costmap_->resizeMap(120, 120, 0.05, -3.0, -3.0);
  costmap_->updateMap(0.0, 0.0, 0.0);
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::NO_INFORMATION);
}

TEST_F(Layered, ALayerThatIsNotClearableKeepsItsMarksThroughACostmapClear)
{
  start(true, true, false);
  show(with_base());
  // what Nav2's "clear the costmap entirely" does: empty the master map and reset every layer
  auto * master = costmap_->getCostmap();
  master->resetMap(0, 0, master->getSizeInCellsX(), master->getSizeInCellsY());
  layer_->reset();
  show(blind());
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::LETHAL_OBSTACLE);
  show(floor_only());  // seeing the floor there still clears it
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::NO_INFORMATION);
}

TEST_F(Layered, RollingWindowKeepsTheBaseInPlaceAsTheRobotMoves)
{
  start(true);
  show(with_base());
  ASSERT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::LETHAL_OBSTACLE);
  show(blind(), 0.0, 0.5);
  EXPECT_EQ(cost_at(kFrontEdge, 0.0), nav2_costmap_2d::LETHAL_OBSTACLE);
}

}  // namespace

int main(int argc, char ** argv)
{
  ::testing::InitGoogleTest(&argc, argv);
  rclcpp::init(argc, argv);
  const int result = RUN_ALL_TESTS();
  rclcpp::shutdown();
  return result;
}
