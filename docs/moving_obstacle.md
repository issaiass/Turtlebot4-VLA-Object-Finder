# Moving obstacle (plan 30-D, 2026-12-11)

A person-sized box crosses the robot's planned path in the simulator, and the robot's reaction is recorded and judged.

## How it runs

`scripts/dev/moving_obstacle.py` (host) starts two helpers and then judges the drive:

| Part | Where | What |
|---|---|---|
| `moving_obstacle_probe.py` | application container | sends the goal (dock to central crossing, 4.7 m), samples 10 times a second: speed, map position, the collision monitor's action, plan updates |
| `moving_obstacle_mover.py` | simulation container | creates a 0.5 x 0.5 x 1.7 m box 2.5 m to one side of the route, waits, walks it across the route at 0.4 m/s, leaves it 2 s, removes it. Its position follows the wall clock; the simulator takes about 3 pose updates a second |
| `obstacle_reaction.py` | `src/vlm_nav/vlm_nav` | the judging rules (no ROS), with `test_obstacle_reaction.py` (5 tests): the start-up and the slowing near the goal are not counted as a reaction |

The crossing point and time come from the baseline drive without a box: the planned route bends north of the straight line, so it passes (-1.03, 0.09) about 14 s after the goal is sent, and the box is timed to arrive there then. The map-to-world transform is read at the start from the robot's pose in both frames. (The home-anchored constants used for other scripts were wrong in this session: the world and map frames were nearly the same, which a first run without a reaction showed.) After each run the robot drives back to the dock.

Run: `python3 scripts/dev/moving_obstacle.py [--baseline]`. Results: `docs/moving_obstacle_2026-12-11_result.json`.

## Result

| Run | Reacted | Stopped | Resumed | Goal reached |
|---|---|---|---|---|
| baseline, no box | no | 0 s | - | yes, 34.5 s |
| box, run 1 | yes | 3.8 s | yes | yes, 41.3 s |
| box, run 2 | yes | 4.3 s | yes | yes, 61.3 s |
| box, run 3 | yes | 3.7 s | yes | yes, 51.8 s |

With the box the robot stopped about 1 m before the crossing point, the collision monitor reported `approach` (the footprint-approach stop), and the robot went on once the box had passed. It stopped and resumed; it did not replan around the box (the route was the same).

## Limits of this test

- Total drive time varies from 41 to 61 s with the box and was 34.5 s without. Most of that variation is in the last metres of the drive (the goal tolerance and the slow approach), not in the stop, so the times are not a measure of the delay the box causes; the stopped time is.
- The box's position is not recorded, so the closest approach is not measured. The simulator has no contact sensor here: the evidence that the robot did not touch the box is that it stood still while the box passed and the monitor named the approach.
- One obstacle size and one speed (0.4 m/s). A faster person, or one who stops on the route, is not tested.
