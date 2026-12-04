// The rules of the depth layer on rendered images: a flat floor, a low round base like the orange cone's, and
// the readings that must not count. The camera is the simulated one measured on 2026-12-04.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <vector>

#include "render_scene.hpp"
#include "vlm_nav_costmap/depth_projection.hpp"

using vlm_nav_costmap::CameraPose;
using vlm_nav_costmap::Cell;
using vlm_nav_costmap::Evidence;
using vlm_nav_costmap::Intrinsics;
using vlm_nav_costmap::Rules;
using vlm_nav_costmap::classify_depth;
using scene::Disc;
using scene::camera_pose;
using scene::kCamera;
using scene::kHeight;
using scene::kWidth;
using scene::render;

namespace
{

Evidence classify(const std::vector<float> & depth, const CameraPose & pose, const Rules & rules = Rules())
{
  return classify_depth(depth.data(), kWidth, kHeight, kCamera, pose, rules);
}

double centre(int index) {return (index + 0.5) * Rules().resolution;}

bool contains(const std::vector<Cell> & cells, const Cell & wanted)
{
  return std::find(cells.begin(), cells.end(), wanted) != cells.end();
}

}  // namespace

TEST(DepthProjection, FlatFloorMarksNothingAndIsSeen)
{
  const auto evidence = classify(render(camera_pose(), {}), camera_pose());
  EXPECT_TRUE(evidence.obstacles.empty());
  EXPECT_GT(evidence.floor.size(), 100u);
}

TEST(DepthProjection, TippedCameraStillSeesAFlatFloor)
{
  const auto pose = camera_pose(0.09);  // about 5 degrees
  const auto evidence = classify(render(pose, {}), pose);
  EXPECT_TRUE(evidence.obstacles.empty());
  EXPECT_GT(evidence.floor.size(), 100u);
}

TEST(DepthProjection, LowConeBaseBelowTheLidarIsMarkedWhereItStands)
{
  const Disc base{1.2, 0.0, 0.32, 0.08};  // the orange cone's base; the lidar plane is at 0.193 m
  const auto evidence = classify(render(camera_pose(), {base}), camera_pose());
  ASSERT_GT(evidence.obstacles.size(), 10u);
  double nearest = 10.0;
  for (const auto & cell : evidence.obstacles) {
    const double off = std::hypot(centre(cell.ix) - base.x, centre(cell.iy) - base.y);
    EXPECT_LE(off, base.radius + Rules().resolution);
    nearest = std::min(nearest, centre(cell.ix));
  }
  EXPECT_NEAR(nearest, base.x - base.radius, 0.08);  // its front edge, the part the robot would hit
}

TEST(DepthProjection, ConeBaseIsStillMarkedCloseToContact)
{
  const Disc base{0.80, 0.0, 0.32, 0.08};  // front edge 0.48 m from the robot centre
  EXPECT_GT(classify(render(camera_pose(), {base}), camera_pose()).obstacles.size(), 10u);
}

TEST(DepthProjection, RemovedObstacleCellsAreSeenAsFloorAgain)
{
  const Disc base{1.2, 0.0, 0.32, 0.08};
  const auto with = classify(render(camera_pose(), {base}), camera_pose());
  const auto without = classify(render(camera_pose(), {}), camera_pose());
  ASSERT_FALSE(with.obstacles.empty());
  const auto cleared = std::count_if(
    with.obstacles.begin(), with.obstacles.end(),
    [&](const Cell & cell) {return contains(without.floor, cell);});
  EXPECT_GT(static_cast<double>(cleared), 0.8 * static_cast<double>(with.obstacles.size()));
}

TEST(DepthProjection, EveryMarkedCellOfARemovedObstacleIsClearedEvenWithFineCells)
{
  // 0.035 m cells as in the global costmap: rows land farther apart than that beyond about 1.3 m.
  Rules rules;
  rules.resolution = 0.035;
  const Disc base{1.2, 0.0, 0.32, 0.08};
  const auto marked = classify(render(camera_pose(), {base}), camera_pose(), rules).obstacles;
  const auto empty = render(camera_pose(), {});
  const auto without = classify_depth(empty.data(), kWidth, kHeight, kCamera, camera_pose(), rules, marked);
  ASSERT_FALSE(marked.empty());
  for (const auto & cell : marked) {
    EXPECT_TRUE(contains(without.floor, cell)) << cell.ix << ", " << cell.iy;
  }
}

TEST(DepthProjection, MarkedCellsStayWhileTheObstacleStandsOrHidesThem)
{
  Rules rules;
  rules.resolution = 0.035;
  const Disc base{1.2, 0.0, 0.32, 0.08};
  std::vector<Cell> marked;
  for (int ix = 20; ix < 60; ++ix) {
    for (int iy = -12; iy < 12; ++iy) {
      const double x = (ix + 0.5) * rules.resolution, y = (iy + 0.5) * rules.resolution;
      if (std::hypot(x - base.x, y - base.y) < base.radius - rules.resolution) {
        marked.push_back({ix, iy});  // on the base
      }
    }
  }
  const Cell hidden{57, 0};  // floor at x = 2.0, behind a 0.3 m high block
  marked.push_back(hidden);
  const auto depth = render(camera_pose(), {base, {1.7, 0.0, 0.1, 0.3}});
  const auto evidence = classify_depth(depth.data(), kWidth, kHeight, kCamera, camera_pose(), rules, marked);
  ASSERT_GT(marked.size(), 100u);
  for (const auto & cell : marked) {
    EXPECT_FALSE(contains(evidence.floor, cell)) << cell.ix << ", " << cell.iy;
  }
}

TEST(DepthProjection, CellsOutsideTheViewAreInNeitherList)
{
  const auto evidence = classify(render(camera_pose(), {}), camera_pose());
  for (const auto & cell : evidence.floor) {
    const double ahead = centre(cell.ix) + 0.06;  // from the camera
    EXPECT_GT(ahead, 0.40);                       // nearer floor is below the picture
    EXPECT_LT(std::fabs(std::atan2(centre(cell.iy), ahead)), 0.66);  // half the 72 degree view, plus a cell
  }
}

TEST(DepthProjection, UnusableReadingsCountForNothing)
{
  for (const float value : {std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity(),
      0.0F, -1.0F, 0.1F, 20.0F})
  {
    const std::vector<float> depth(kWidth * kHeight, value);
    const auto evidence = classify(depth, camera_pose());
    EXPECT_TRUE(evidence.obstacles.empty()) << value;
    EXPECT_TRUE(evidence.floor.empty()) << value;
  }
}

TEST(DepthProjection, SurfacesAboveTheRobotAreIgnored)
{
  // Only the top rows read, and what they hit is above 0.60 m.
  std::vector<float> depth(kWidth * kHeight, std::numeric_limits<float>::infinity());
  std::fill(depth.begin(), depth.begin() + static_cast<std::ptrdiff_t>(kWidth * 10), 2.0F);
  const auto evidence = classify(depth, camera_pose());
  EXPECT_TRUE(evidence.obstacles.empty());
  EXPECT_TRUE(evidence.floor.empty());
}

TEST(DepthProjection, ALoneNoisyPixelMarksNothing)
{
  auto depth = render(camera_pose(), {});
  depth[150 * kWidth + 160] = 0.5F;
  EXPECT_TRUE(classify(depth, camera_pose()).obstacles.empty());
}

TEST(DepthProjection, UnusableInputIsRefused)
{
  const std::vector<float> depth(kWidth * kHeight, 1.0F);
  EXPECT_THROW(classify_depth(nullptr, kWidth, kHeight, kCamera, camera_pose(), Rules()), std::invalid_argument);
  EXPECT_THROW(classify_depth(depth.data(), 0, kHeight, kCamera, camera_pose(), Rules()), std::invalid_argument);
  EXPECT_THROW(
    classify_depth(depth.data(), kWidth, kHeight, Intrinsics{0.0, 1.0, 0.0, 0.0}, camera_pose(), Rules()),
    std::invalid_argument);
  Rules rules;
  rules.pixel_step = 0;
  EXPECT_THROW(classify(depth, camera_pose(), rules), std::invalid_argument);
}
