// The rules of the depth layer on rendered images: a flat floor, a low round base like the orange cone's, and
// the readings that must not count. The camera is the simulated one measured on 2026-12-04.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <vector>

#include "vlm_nav_costmap/depth_projection.hpp"

using vlm_nav_costmap::CameraPose;
using vlm_nav_costmap::Cell;
using vlm_nav_costmap::Evidence;
using vlm_nav_costmap::Intrinsics;
using vlm_nav_costmap::Rules;
using vlm_nav_costmap::classify_depth;

namespace
{

constexpr std::size_t kWidth = 320;
constexpr std::size_t kHeight = 240;
const Intrinsics kCamera{221.765, 221.765, 160.0, 120.0};

/// Camera at x = -0.06, 0.244 m above the floor, looking along +x, tipped down by `pitch` radians.
CameraPose camera_pose(double pitch = 0.0)
{
  const double c = std::cos(pitch), s = std::sin(pitch);
  // columns: optical x (right) = -y; optical y (down); optical z (forward)
  return {{0.0, -s, c, -1.0, 0.0, 0.0, 0.0, -c, -s}, {-0.06, 0.0, 0.244}};
}

/// A flat round obstacle standing on the floor.
struct Disc
{
  double x, y, radius, top;
};

/// Depth image of the floor plus the discs, found by walking along each pixel's ray.
std::vector<float> render(const CameraPose & pose, const std::vector<Disc> & discs)
{
  std::vector<float> depth(kWidth * kHeight, std::numeric_limits<float>::infinity());
  const auto & r = pose.rotation;
  for (std::size_t v = 0; v < kHeight; ++v) {
    for (std::size_t u = 0; u < kWidth; ++u) {
      const double x = (static_cast<double>(u) - kCamera.cx) / kCamera.fx;
      const double y = (static_cast<double>(v) - kCamera.cy) / kCamera.fy;
      const double dx = r[0] * x + r[1] * y + r[2];
      const double dy = r[3] * x + r[4] * y + r[5];
      const double dz = r[6] * x + r[7] * y + r[8];
      for (double z = 0.05; z < 6.0; z += 0.004) {
        const double px = pose.translation[0] + dx * z;
        const double py = pose.translation[1] + dy * z;
        const double pz = pose.translation[2] + dz * z;
        const bool in_disc = std::any_of(
          discs.begin(), discs.end(), [&](const Disc & d) {
            return pz <= d.top && std::hypot(px - d.x, py - d.y) <= d.radius;
          });
        if (in_disc || pz <= 0.0) {
          depth[v * kWidth + u] = static_cast<float>(z);
          break;
        }
      }
    }
  }
  return depth;
}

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
