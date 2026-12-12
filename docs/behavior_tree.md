# Project behaviour tree (plan 30-B, 2026-12-11)

File: `src/vlm_nav_bringup/config/behavior_trees/vlm_navigate_to_pose.xml`. It is built from stock Nav2 and BehaviorTree.CPP nodes only; no plugin was written for it.

## What it does

1. **Look before moving.** The path to the goal is computed once, so a goal no path reaches fails before the robot moves. Then the robot turns once on the spot (6.28 rad), so the camera sees all around. A blocked turn does not fail the goal (`ForceSuccess`). The turn takes about 11 to 12 s.
2. **Navigate** with replanning at 1 Hz, as Nav2's `navigate_to_pose_w_replanning_and_recovery`.
3. **Back out when blocked.** When the path is blocked or the controller fails, each recovery round does: clear both costmaps, back out 0.30 m at 0.05 m/s (the envelope's back-out speed), wait 3 s, turn 1.57 rad, then try again. After 6 rounds the goal fails (Nav2 status 6, aborted).

"Look" here means the robot turns to see around before it drives. It does not ask the VLM: the mission and the agent look with the VLM when they arrive. This was the operator's choice on 2026-12-11 over a custom node that would call the agent bridge.

## Where it is used

It is opt-in: a goal names the file in its `behavior_tree` field. `RosExecutor.navigate` (the mission's route stops) does so, with the path of the file in the application container (`BEHAVIOR_TREE` in `ros_executor.py`). The agent's navigations keep Nav2's default tree, because it moves many times a mission and a 12 s turn before each would slow it a lot. Set `VLM_BT_XML=` (empty) for the gateway to turn the tree off for route stops.

Cost: every route stop now starts with a turn of about 12 s.

## A fault this found

Nav2's `BackUp` never moved this robot. The velocity smoother had `min_velocity` of 0.0 for x, so every reverse command was cut to zero and BackUp ran its 10 s and timed out without moving. The same was true of Nav2's default tree. `nav2.yaml` now allows -0.05 m/s, the envelope's back-out speed, and `test_behavior_tree.py` checks that the tree's back-out speed fits both the smoother and the envelope.

## Test (30-B.2)

`python3 scripts/dev/blocked_path_bt.py` (`blocked_path_ring.py` in the simulation container, `moving_obstacle_probe.py` in the application container). A closed ring of four boxes surrounds the goal (1, 8). The lidar sees 8 m, so the ring is not in the costmap at the start and the tree starts normally. The robot is sent from the dock with the project tree; node changes come from `/behavior_tree_log`. Results: `docs/behavior_tree_blocked_path_result.json`.

| Event | Result |
|---|---|
| Goal check, then the turn | goal check passed in 0.1 s; the turn ran 12.2 s |
| Robot drives to the ring | stopped 2.1 m from the goal when the ring entered the costmap (about 64 s) |
| Recovery rounds | 6, each: clear, back out, wait 3 s, turn |
| Back-outs | moved 0.21, 0.23, 0.27, 0.24, 0.27 and 0.39 m (AMCL pose; 0.30 m commanded) |
| End | the goal failed after the sixth round, status 6, at 145.7 s; the robot stayed 2.4 m from it |

A first attempt used a wall across the whole floor and was dropped: the global costmap holds only what the lidar has seen, so the planner kept routing around the unseen ends of the wall and the recovery never ran.

Unit tests: `test_behavior_tree.py` (7): stock nodes only; look first, and a blocked turn does not fail the goal; the goal is checked before the turn; the round runs clear, back out, wait, turn; the back-out speed fits the envelope and the smoother.

## Limits

- Six back-outs measured in one scenario (a sealed goal). A path blocked by a moving obstacle is covered by 30-D, where the collision monitor stops the robot first and the tree is not involved.
- The back-out checks the local costmap behind the robot only; there is no rear sensor beyond the lidar.
- The mission's live runs now use the tree. One mission was run through the gateway with it (one stop, the central crossing): it finished in 110 s, done. A route of several stops with the PDF was not rerun.
