# Blocked corridor on the planned route (plan 31-RP.1)

**What it does.** Puts a 2 m wide corridor (two side walls, 2 m long) across the route from the robot to the central crossing, with a barrier across its middle,
then asks the planner for the route again. The robot does not move: only planning requests and static boxes in the simulator are used.

**How to run.**
- `scripts/dev/blocked_corridor.sh place`: reads the robot's pose in the simulator (`blocked_corridor_world_pose.py`), plans the baseline route,
  places three boxes (`rp_wall_0`, `rp_wall_1`, `rp_barrier`) in the simulator, waits 6 s, plans again and writes `result.json` to `/tmp/claude-1000/blocked_corridor/`.
- `scripts/dev/blocked_corridor.sh remove`: removes the three boxes.

**Frames.** The map frame and the simulator's world frame differ: the robot is at (-3.0, -1.0) in the map and at (-0.09, -0.75) with a heading 0.76 rad
different in the world. The script computes that transform from the robot's pose in both frames, and places the boxes in world coordinates.
Placing them at map coordinates put them 1.5 to 3 m away from the route, which an early run showed (the planner then went straight through).

**Result (2026-12-10).**

| | Value |
|---|---|
| Route before the corridor | 4.61 m |
| Route with the corridor | 5.12 m (goes around; +0.51 m) |
| Closest approach to the barrier centre | 1.25 m |
| Boxes present in the world | 3 (checked with `gz service .../scene/info`) |

Data: `docs/blocked_corridor_2026-12-10_result.json` and `docs/blocked_corridor_2026-12-10_setup.json`.

**Limits.**
- One corridor, one route, one run. The planner's answer is not the robot's drive: whether the robot follows the detour safely is 31-RP.2.
- The boxes are static models: the planner only learns of them through the lidar and the costmap. The 6 s settle time was enough here; not measured lower.
- The warehouse map has few walls near the start, so the corridor is built with boxes rather than taken from the map.
- The boxes are not in the map file: they exist in the simulator world only, and only until `remove`.

## 31-RP.2 run (2026-12-10): the robot drives with the corridor in place

Mission `9960e9f20f2b` ("go to the central crossing") was planned and approved through the API with the corridor in the simulator, then run.

- **Detour: yes.** The robot's world positions, sampled during the run, went around the outside of both side walls, never inside the corridor; the closest sample to the barrier was about 1.7 m. The planner's detour is the same one measured in RP.1.
- **Mission record: stop 1 "done"**, with a photo, after 94 s.
- **Robot position at the end: not at the stop.** AMCL and the map transform both put the robot at about (-0.01, 0.51) in the map frame, 1.1 m from the central crossing (1.0, 0.0). The application log shows several `follow_path` aborts and one `spin failed` before a final "Reached the goal" and "Goal succeeded". The stop was marked done from that last result, and the photo was taken 1.1 m from the stop.
- **Boxes removed afterwards:** zero left in the world.

**Open defect:** the mission marks a stop done without checking the final position against the stop. Found by this run; not fixed here. It must be checked before the replanning test counts as a pass.

## Choosing the corridor

`scripts/dev/blocked_corridor.sh place` takes three optional settings, read from the environment:

- `BLOCKED_ZONE` (default `central crossing`): the zone whose route gets the corridor, for example `BLOCKED_ZONE="home dock"`.
- `BLOCKED_AT` (default 1.5) and `BLOCKED_LENGTH` (default 1.5): where the corridor centre sits along the route, and the length of its side walls, in metres.

The placement refuses a route that is too short for the corridor. The run must then not start: check that the placement printed three boxes before approving the mission.

The RP.2 result (passed, dock route, 0.8 m / 1.2 m) is in [blocked_corridor_rp2_2026-12-10.md](blocked_corridor_rp2_2026-12-10.md).
