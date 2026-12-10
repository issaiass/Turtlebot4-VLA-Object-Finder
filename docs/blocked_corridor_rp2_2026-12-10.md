# 31-RP.2: replanning around a blocked corridor (2026-12-10)

**Result: passed.** The robot replanned around the corridor while moving and reached the stop. The stop was marked done only after the robot's own position agreed (within 0.5 m).

Run: mission `289de71c6847` ("go to the home dock"). Corridor placed 0.8 m ahead of the robot on the 3.03 m route, 2.0 m wide, 1.2 m long, barrier across the middle, 3 boxes. Route with the corridor: 5.42 m. Recorded in [blocked_corridor_rp2_2026-12-10_result.json](blocked_corridor_rp2_2026-12-10_result.json).

| Check | Result |
|---|---|
| Replanned around the corridor | yes: the robot went out past the east end of the barrier and curved back to the dock |
| Stop 1 (dock, -3.0, -1.0) | **done**; AMCL 0.21 m from the stop at its closest sample, within the 0.5 m tolerance |
| Nav2 goal | succeeded ~30 s after the start |
| Boxes removed | yes; 0 left in the world |

## What was wrong before (and why the earlier run looked like a mismatch)

The first RP.2 run marked stop 1 done 1.1 m short. The rerun showed Nav2 "goal succeeded" while AMCL was 0.9 m away. The cause was not a Nav2 bug.

- `nav2.yaml` set AMCL's `base_frame_id` to `base_footprint`. The robot's TF tree has no `base_footprint`; it publishes `odom -> base_link`. AMCL could not compute a pose, so `/amcl_pose` stalled at its last value while the robot moved.
- Fix: `base_frame_id: base_link` (image rebuilt, signed, application recreated). AMCL then follows the robot.
- After each application restart AMCL starts from its configured initial pose. It has to be re-seeded to the robot's real pose, and the operator confirms the position (`POST /api/position/confirm`). This run was seeded from the last pose AMCL tracked before the restart, and the robot had not moved since.

## Evidence that AMCL tracks the robot

During the home-dock drive, the recorder sampled Gazebo's ground-truth pose and AMCL together. Both moved about 2.7 m. Their paths have the same shape under a rigid rotation of about -88°, which is the same as the fit from the earlier run (-87.6°). So AMCL follows the robot's motion. The absolute offset between the map and the simulator's world is set by the seed and is not independently fixed; it is the operator's confirmation that carries it.

## Changes in this turn

- `stop` check (from earlier): done only if AMCL is within 0.5 m after Nav2 succeeds.
- **Unreachable stop now pauses the mission** and waits for the operator (31-RP.2 requirement: "stops and asks the operator if no route exists"). Before, it recorded the stop and carried on to the next one. Resume goes on with the stops still pending; Cancel ends the mission. A resumed route restarts its stop loop (gateway), and a resumed run skips finished stops.
- `scripts/dev/blocked_corridor.sh place` takes `BLOCKED_ZONE`, `BLOCKED_AT` and `BLOCKED_LENGTH`.
- Tests: `test_an_unreachable_stop_waits_for_the_operator_and_resume_skips_finished_stops` (new); `test_unreachable_stop_is_recorded_with_reason` and `test_a_stop_the_robot_is_not_at_is_not_done` updated to expect the pause. Full suite: 1116 passed, 1 skipped.

## Not covered

- The corridor was on the dock route, not the central crossing: the robot's start is about 1.2 m from the crossing, too short for the corridor.
- The pause on an unreachable stop has unit tests, but it was not run live: no placement in this sim fully blocks a route.
- Clearance to the corridor walls was not measured; the robot did not stop, get stuck, or collide.
- The map-to-world offset relies on the operator's position confirmation, as described above.
