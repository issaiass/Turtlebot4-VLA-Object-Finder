// Renders depth images of a flat floor with round low obstacles, for the tests.
#ifndef RENDER_SCENE_HPP_
#define RENDER_SCENE_HPP_

#include <algorithm>
#include <cmath>
#include <limits>
#include <vector>

#include "vlm_nav_costmap/depth_projection.hpp"

namespace scene
{

using vlm_nav_costmap::CameraPose;
using vlm_nav_costmap::Intrinsics;

constexpr std::size_t kWidth = 320;
constexpr std::size_t kHeight = 240;
inline const Intrinsics kCamera{221.765, 221.765, 160.0, 120.0};

/// Camera at x = -0.06, 0.244 m above the floor, looking along +x, tipped down by `pitch` radians.
inline CameraPose camera_pose(double pitch = 0.0)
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
inline std::vector<float> render(const CameraPose & pose, const std::vector<Disc> & discs)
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

}  // namespace scene

#endif  // RENDER_SCENE_HPP_
