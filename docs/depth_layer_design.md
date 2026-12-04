# Design: depth obstacle layer for Nav2 (plan task 10.1)

Status: approved 2026-12-04 (own plugin, both costmaps, back-out check later; benchmark postponed). Steps 1 to 3 are
done: core, plugin, both costmaps, and a costmap check without motion. Step 4, driving near the cone, was run on
2026-12-04, and the benchmark (step 5) passed 18 of 18 trials (results and limits in
[validation.md](validation.md)). The back-out check followed and passed a driving test.
Switch the layer off with `DEPTH_LAYER=false` in `.env`.

## Problem

Nav2 here sees obstacles only through the lidar, 0.193 m above the floor. The orange cone's base (radius 0.32 m,
0.08 m high) is below that plane and absent from the static map. In the benchmark the robot drove against it
(sitting-person trial 2 of the 2026-12-03 run).

## Measured on the running simulation (2026-12-04)

| Item | Value |
|---|---|
| Depth topic | `/camera/aligned_depth/image_raw`, `32FC1`, 320 x 240, about 2 Hz |
| Frame | `oakd_rgb_camera_optical_frame`, 0.244 m above `base_footprint`, 0.06 m behind it, level |
| Focal length | 221.8 px, so about 72 degrees wide and 57 degrees high |
| Floor first visible | about 0.45 m ahead of the camera |
| Top of a 0.08 m obstacle visible | from about 0.30 m ahead of the camera |
| Application container memory | 688 MiB of a 768 MiB limit |

## What gets built

A new C++ package `vlm_nav_costmap` with two parts.

1. **Core library, no ROS.** Input: depth image, intrinsics, camera-to-floor transform. Output: floor points that
   are obstacles, and floor cells the camera saw to be empty. This is what the gtests cover.
2. **Plugin** `DepthObstacleLayer` (a `nav2_costmap_2d::CostmapLayer`, loaded with pluginlib). It subscribes to the
   depth image and camera info, looks up the transform at the image time, and updates its cells.

Rules:

| Rule | Starting value (a parameter) |
|---|---|
| Obstacle height above the floor | 0.03 to 0.60 m (below is floor noise, above the robot passes) |
| Range used | 0.30 to 3.0 m |
| Points needed to mark a cell | 3 |
| Clearing | only a cell with no point at obstacle height where the camera now sees bare floor: floor points in the cell, or, for a marked cell between distant image rows, the ray to its centre reaching floor there or beyond |
| Memory of unseen cells | kept until the floor is seen there, also through Nav2 clearing the costmaps (`clearable: false` in `nav2.yaml`); no time expiry. A wrong mark that is out of view stays until a restart |
| Stale or missing images | no marking, no clearing, and a throttled warning; the lidar layer keeps working |

Keeping unseen cells matters: the camera sees only forward, so an obstacle leaves its view as the robot turns past.

The layer is added to the local and global costmaps before inflation, combined by maximum, so it can add obstacles
and never removes one the lidar or map reports.

## Choice: own plugin or stock Nav2

Nav2's `ObstacleLayer` or `VoxelLayer` fed with a point cloud from `depth_image_proc` could mark the cone base with
configuration only.

| | Stock layers | Own plugin (proposed) |
|---|---|---|
| Effort | small | large |
| Floor removal, retention outside view | limited to what the parameters allow | explicit and tested |
| Extra processing | point cloud node and its memory | none beyond the plugin |
| Shows C++ and pluginlib work | no | yes (the plan asks for it) |

## What this does not fix

- **Backing out into something never seen.** Since 2026-12-04 the back-out also reads the global depth layer: it picks
  a side with at least 0.15 m of free travel before a marked cell and stops with 0.05 m left (body radius 0.19 m). The
  camera sees only forward, so a low obstacle behind that was never in view is still unknown. Without depth layer data
  or a robot pose the back-out uses the lidar alone.
- **Obstacles never seen**, for example behind the robot at start.
- **Search viewpoints** are chosen on the static `/map`. A viewpoint next to a depth obstacle may now fail to plan.
- **The collision monitor** also uses only the lidar.
- **Real hardware.** Simulated depth has no noise. Thresholds need task 10.5 (a real OAK-D recording).

## Risks

- Floor wrongly marked as obstacle would block the robot everywhere. Tests cover a flat floor and a tilted camera.
- Detected targets (crate, barrel) gain low parts as obstacles, so some close approach goals may become unreachable.
  Only a benchmark run shows how often.
- Memory: raise `APPLICATION_MEMORY` from 768 MiB to 1 GiB.
- Planner and controller load rises with the second source; measure it.

## Tests and acceptance

1. gtest on the core: flat floor marks nothing; a 0.08 m step is marked; NaN, infinite and zero depth are ignored;
   a cell outside view is kept; a removed obstacle in view is cleared.
2. gtest that pluginlib loads the layer into a costmap.
3. Simulation, no motion: from home the cone is 6 m away, beyond the 3 m range, so a test disc of the base's size
   (radius 0.32 m, 0.08 m high) is added 1.2 m ahead and removed again; clear floor must stay unmarked.
4. Simulation, with approval: drive goals beside the cone; the robot keeps clear of its base (checked against the
   Gazebo pose, not odometry).
5. Benchmark before and after, so a change in pass rate can be attributed.

## Steps

| Step | Work | Moves the robot |
|---|---|---|
| 1 | Package, core library, gtests, CI job that builds it in a ROS container | no |
| 2 | Plugin, parameters, launch configuration, memory limit | no |
| 3 | Costmap check from home | no |
| 4 | Driving tests near the cone | yes |
| 5 | Benchmark | yes |

## Decisions

Answered 2026-12-04: 1 own plugin; 2 both; 3 later; 4 not now, the benchmark is postponed, so the layer will have
no same-code baseline unless one is run before step 2 changes the robot.
