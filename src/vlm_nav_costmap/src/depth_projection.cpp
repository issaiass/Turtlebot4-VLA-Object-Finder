#include "vlm_nav_costmap/depth_projection.hpp"

#include <cmath>
#include <map>
#include <stdexcept>
#include <utility>

namespace vlm_nav_costmap
{
namespace
{

struct Count
{
  int obstacle = 0;
  int floor = 0;
};

void check(const float * depth, std::size_t width, std::size_t height, const Intrinsics & camera, const Rules & rules)
{
  if (depth == nullptr || width == 0 || height == 0) {
    throw std::invalid_argument("depth image is empty");
  }
  if (!(std::isfinite(camera.fx) && std::isfinite(camera.fy) && camera.fx > 0.0 && camera.fy > 0.0 &&
    std::isfinite(camera.cx) && std::isfinite(camera.cy)))
  {
    throw std::invalid_argument("camera intrinsics are not usable");
  }
  if (!(rules.resolution > 0.0 && rules.pixel_step > 0 && rules.min_obstacle_points > 0 &&
    rules.min_floor_points > 0 && rules.min_range < rules.max_range &&
    rules.min_obstacle_height < rules.max_obstacle_height))
  {
    throw std::invalid_argument("rules are not usable");
  }
}

}  // namespace

Evidence classify_depth(
  const float * depth, std::size_t width, std::size_t height, const Intrinsics & camera,
  const CameraPose & pose, const Rules & rules)
{
  check(depth, width, height, camera, rules);
  std::map<std::pair<int, int>, Count> cells;
  const auto step = static_cast<std::size_t>(rules.pixel_step);
  const auto & r = pose.rotation;
  const auto & t = pose.translation;
  for (std::size_t v = 0; v < height; v += step) {
    for (std::size_t u = 0; u < width; u += step) {
      const double z = static_cast<double>(depth[v * width + u]);
      if (!std::isfinite(z) || z < rules.min_range || z > rules.max_range) {
        continue;
      }
      const double x = (static_cast<double>(u) - camera.cx) * z / camera.fx;
      const double y = (static_cast<double>(v) - camera.cy) * z / camera.fy;
      const double px = r[0] * x + r[1] * y + r[2] * z + t[0];
      const double py = r[3] * x + r[4] * y + r[5] * z + t[1];
      const double pz = r[6] * x + r[7] * y + r[8] * z + t[2];
      if (!std::isfinite(px) || !std::isfinite(py) || !std::isfinite(pz) ||
        pz > rules.max_obstacle_height || pz < -rules.floor_tolerance)
      {
        continue;
      }
      Count & count = cells[{static_cast<int>(std::floor(px / rules.resolution)),
          static_cast<int>(std::floor(py / rules.resolution))}];
      if (pz > rules.min_obstacle_height) {
        ++count.obstacle;
      } else {
        ++count.floor;
      }
    }
  }
  Evidence evidence;
  for (const auto & [key, count] : cells) {
    if (count.obstacle >= rules.min_obstacle_points) {
      evidence.obstacles.push_back({key.first, key.second});
    } else if (count.obstacle == 0 && count.floor >= rules.min_floor_points) {
      evidence.floor.push_back({key.first, key.second});
    }
  }
  return evidence;
}

}  // namespace vlm_nav_costmap
