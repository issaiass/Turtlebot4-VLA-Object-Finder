# Checking the lidar against the map

A robot that is picked up and put down changes neither AMCL nor the wheel odometry, so the odometry rules in
`localization.py` do not see it, and missions marked stops done in the wrong place ([kidnapped_robot.md](kidnapped_robot.md)).
This check compares AMCL with what the lidar sees. Measured 2026-12-16, simulation only.

## How it works

Each lidar scan is drawn on the map at the pose AMCL claims. The **fit** is the share of beam endpoints that land within
0.2 m of a mapped wall (`scan_match.py`).

| When | Rule | If it fails |
|---|---|---|
| Always, idle or driving | fit under 35% for 2 s | localization fault: the goal is cancelled and the mission pauses |
| Before a stop counts as reached | robot still for 1 s, then the median fit must be 55% or more | localization fault: the stop stays pending and the mission pauses |
| Before a stop counts as reached | no scan could be scored at all | the same (fails closed) |
| On the drive home | either of the above | the mission pauses instead of writing its report |

There are two limits because a moving robot scores much lower than a still one. At the true pose a still robot scored
0.60 or more on the test route; while driving, with AMCL under 10 cm off, it dipped to 0.43. A first version with 55% at
all times paused 8 of 9 missions in which nobody had touched the robot.

The operator clears the fault as for any localization fault, by confirming the position. `VLM_SCAN_CHECK=0` in `.env`
turns the check off (the gateway has to be recreated).

## Results

The same 63 trials as [kidnapped_robot.md](kidnapped_robot.md): six moves and a control, standing and mid-drive, three times.

| The robot was moved (54 trials) | Before | After |
|---|---|---|
| Health fault, mission paused | 18 | **52** |
| Stop marked done, robot within 0.5 m of it | 14 | 2 |
| **Stop marked done, robot somewhere else** | **16** | **0** |
| Paused as unreachable | 5 | 0 |
| Left in `running` (the timeout bug, since fixed) | 1 | 0 |

| Nobody touched the robot (27 drives) | Result |
|---|---|
| Stop marked done, correctly | 22 |
| **Paused by this check: false alarm** | **2** (fit 52% and 46% at arrival, robot 0.27 and 0.20 m from the stop) |
| Paused as unreachable, `no robot pose after the goal` | 3 (all to the same goal; this is raised before the check runs) |

The 27 are the 9 controls and 18 drives to six other goals, three times each. The limits were chosen before the 18 were run.

## Limits

- **It costs false pauses:** 2 of the 24 untouched drives that reached the check. The limits were not tuned further,
  because that would be fitting them to the trials that measure them.
- **It stops more than strictly needed.** After a 0.5 m move AMCL often recovers by itself; 7 of those 9 now pause.
- It detects, it does not recover. A person still has to tell the robot where it is, or a tag has to.
- Simulation, one map, a clean lidar. The limits must be measured again on the real robot and on any other map. A place
  with much that is not on the map (pallets, people) will score lower.
- Only missions that drive through `RosExecutor` have the arrival check. Agent missions and the Navigator tab do not.
- The `no robot pose after the goal` failures in the table above were a separate bug, fixed afterwards: AMCL publishes
  only when the robot moves, and is now asked for a pose. Rerun with the fix: 17 of 18 drives to the six goals done
  (the other one aborted in Nav2), all 9 controls done, all 54 moves paused, no stop marked done in the wrong place.

## Run it again

```bash
KIDNAP_CODE=src/vlm_nav scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl standing straight driving
KIDNAP_CODE=src/vlm_nav REPEATS=3 scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl healthy
```

The trials behind this page: `benchmark/scan-map-check-2026-12-16/trials.jsonl`. In one repeat Nav2 aborted all seven
mid-drive trials before the robot moved, the control included; those seven were run again on a fresh stack.
