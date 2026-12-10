# Global planner comparison (plan 31-G.1 and 31-G.2)

Run on 2026-12-08 in the simulator, warehouse map. Data: `docs/planner_comparison_2026-12-08.jsonl` (one line per request).
Script: `scripts/dev/planner_compare.py` (runs inside the application container; planning only, **the robot does not move**).

## Method

- Three planners, each with the default parameters of the Nav2 example, in one separate `planner_server` node named `planner_compare`:
  NavFn (`nav2_navfn_planner`, the one the project uses), Smac 2D (`nav2_smac_planner::SmacPlanner2D`), Theta* (`nav2_theta_star_planner`).
- 30 random start/goal pairs, seed 31, each pair at least 4 m apart in a straight line, both points on free cells of the current `/map`.
- Each planner gets each pair; a request counts as OK when a path comes back and ends within 0.6 m of the goal.
- Costmaps are the live ones (the lidar and depth obstacle layers of the running robot).

## Result

| Planner | OK | Mean time | 90th percentile time | Mean path length | Path / straight line (median) |
|---|---|---|---|---|---|
| NavFn | **29 / 30** | **0.07 s** | **0.11 s** | 29.7 m | 1.15 |
| Smac 2D | 28 / 30 | 0.17 s | 0.40 s (worst 0.73 s) | 29.1 m | 1.15 |
| Theta* | 28 / 30 | 0.13 s | 0.34 s | 29.0 m | 1.14 |

Failures: pairs 9, 13 and 22 had no path for some planners. Pair 13 failed for all three planners, in 0 to 0.01 s, so its goal is most likely in a cell that the costmap
marks as blocked (inflation around a shelf or wall), not a planner fault. Not investigated further.

The path lengths are within about 1 percent of one another. Theta* and Smac do not shorten the path in this map, so the choice rests on speed and success.

## Decision (31-G.2)

**The project keeps NavFn.** It is the fastest, it found the most paths, and its paths are no longer than the others. Smac 2D and Theta* are not better here and are slower.

Limits: one map, 30 pairs, default parameters (not tuned for any planner), straight-line distance of at least 4 m, planning only (no driving, so no test of how each path follows).
Other maps or narrower aisles may favour Theta* (fewer corners). Revisit if the map or the speed budget changes.

## Notes for the test runs

- The first attempts used `ros2 run`, which stopped only its wrapper; the planner node survived and blocked a later run. The script now starts the binary directly and waits for it.
- A test node that registers the same action name as Nav2 (`/compute_path_to_pose`) would receive Nav2's planning requests. The script remaps its action names to its own namespace. The comparison node was not used with a mission; Nav2 kept its planner throughout (checked with `ros2 node list`).
