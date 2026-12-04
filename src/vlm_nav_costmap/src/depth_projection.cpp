#include "vlm_nav_costmap/depth_projection.hpp"

#include <cmath>
#include <map>
#include <stdexcept>
#include <utility>

namespace vlm_nav_costmap
{
namespace
{

constexpr double kDepthSlack = 0.005;  // metres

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

/// True when the pixel aimed at this cell's floor centre, or just beyond it, measured floor at least that far away.
bool sees_floor_at(
  const Cell & cell, const float * depth, std::size_t width, std::size_t height, const Intrinsics & camera,
  const CameraPose & pose, const Rules & rules)
{
  const auto & r = pose.rotation;
  const auto & t = pose.translation;
  const double dx = (cell.ix + 0.5) * rules.resolution - t[0];
  const double dy = (cell.iy + 0.5) * rules.resolution - t[1];
  const double dz = -t[2];
  // floor point in the optical frame: the transposed rotation
  const double x = r[0] * dx + r[3] * dy + r[6] * dz;
  const double y = r[1] * dx + r[4] * dy + r[7] * dz;
  const double z = r[2] * dx + r[5] * dy + r[8] * dz;
  if (!(z >= rules.min_range && z <= rules.max_range)) {
    return false;
  }
  const double u = std::round(camera.fx * x / z + camera.cx);
  const double v = std::floor(camera.fy * y / z + camera.cy);  // the row above: a ray that lands at or past the cell
  if (!(u >= 0.0 && v >= 0.0 && u < static_cast<double>(width) && v < static_cast<double>(height))) {
    return false;
  }
  const double measured = static_cast<double>(depth[static_cast<std::size_t>(v) * width + static_cast<std::size_t>(u)]);
  if (!std::isfinite(measured) || measured < z - kDepthSlack) {
    return false;  // no reading, or something stands in front
  }
  const double px = (u - camera.cx) * measured / camera.fx;
  const double py = (v - camera.cy) * measured / camera.fy;
  const double above = r[6] * px + r[7] * py + r[8] * measured + t[2];
  return above <= rules.min_obstacle_height && above >= -rules.floor_tolerance;
}

}  // namespace

Evidence classify_depth(
  const float * depth, std::size_t width, std::size_t height, const Intrinsics & camera,
  const CameraPose & pose, const Rules & rules, const std::vector<Cell> & marked)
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
  for (const auto & cell : marked) {
    const auto found = cells.find({cell.ix, cell.iy});
    const bool already_decided = found != cells.end() &&
      (found->second.obstacle > 0 || found->second.floor >= rules.min_floor_points);
    if (!already_decided && sees_floor_at(cell, depth, width, height, camera, pose, rules)) {
      evidence.floor.push_back(cell);
    }
  }
  return evidence;
}

}  // namespace vlm_nav_costmap
