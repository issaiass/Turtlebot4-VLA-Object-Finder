// Turns one depth image into evidence about floor cells: where an obstacle stands, and where bare floor was seen.
// No ROS here, so the rules can be tested on synthetic images (docs/depth_layer_design.md).
#ifndef VLM_NAV_COSTMAP__DEPTH_PROJECTION_HPP_
#define VLM_NAV_COSTMAP__DEPTH_PROJECTION_HPP_

#include <array>
#include <cstddef>
#include <vector>

namespace vlm_nav_costmap
{

/// Pinhole camera, in pixels.
struct Intrinsics
{
  double fx, fy, cx, cy;
};

/// Pose of the camera's optical frame (x right, y down, z forward) in a frame whose z = 0 plane is the floor.
struct CameraPose
{
  std::array<double, 9> rotation;  ///< row major: floor = rotation * optical + translation
  std::array<double, 3> translation;
};

struct Rules
{
  double min_obstacle_height = 0.03;  ///< at or below this height a point is floor
  double max_obstacle_height = 0.60;  ///< above this the robot passes underneath
  double floor_tolerance = 0.05;      ///< points farther below the floor than this are not used
  double min_range = 0.30;            ///< metres along the optical axis
  double max_range = 3.0;
  double resolution = 0.05;           ///< cell size, metres
  int min_obstacle_points = 3;        ///< points in a cell before it is marked
  int min_floor_points = 3;           ///< floor points in a cell before it may be cleared
  int pixel_step = 1;                 ///< use every n-th pixel in both directions
};

/// Cell (ix, iy) covers [ix, ix + 1) * resolution in x, and the same in y.
struct Cell
{
  int ix, iy;
  bool operator==(const Cell & other) const {return ix == other.ix && iy == other.iy;}
};

struct Evidence
{
  std::vector<Cell> obstacles;  ///< enough points at obstacle height: mark
  std::vector<Cell> floor;      ///< floor seen and no point at obstacle height: may be cleared
};

/// Classify `depth` (metres, row major, width * height values; NaN, infinity, and zero mean no reading).
/// A cell in neither list was not seen well enough: whatever is known about it should be kept.
/// Far away, image rows land on the floor farther apart than a cell is wide, so some cells never receive a point.
/// For the cells in `marked`, the camera (assumed upright) is therefore also asked directly: a cell with no point
/// at obstacle height is listed as floor when the ray aimed at its centre, or just past it, reaches bare floor there
/// or beyond.
/// Throws std::invalid_argument for a missing image, a size of zero, or unusable intrinsics or rules.
Evidence classify_depth(
  const float * depth, std::size_t width, std::size_t height, const Intrinsics & camera,
  const CameraPose & pose, const Rules & rules, const std::vector<Cell> & marked = {});

}  // namespace vlm_nav_costmap

#endif  // VLM_NAV_COSTMAP__DEPTH_PROJECTION_HPP_
