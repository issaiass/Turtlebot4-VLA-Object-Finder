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

### Agent missions and the Navigator tab

They drive with their own Nav2 clients, so they ask the gateway instead of scoring scans a second time. The gateway
serves a `std_srvs/Trigger` service, `/vlm_nav/arrival_check`; it answers when the same rule as above (settle 1 s, then
the median fit) has run on new scans, and says why when it fails. One place keeps the fault, so the status bar, the
planned missions and the confirm-the-position button all see it.

| After Nav2 says the drive succeeded | If it fails |
|---|---|
| The robot's own pose is more than 0.5 m from the target | The drive failed, like any other failed drive. The agent carries on, the Navigator skips that viewpoint. |
| The lidar does not match the map | The agent mission **stops** and pauses, with the reason in its event log. The Navigator request is aborted, and the search does not go on to the next viewpoint. |
| The gateway serves no check (`VLM_SCAN_CHECK=0`, or it is not up) | No lidar check; the drive is judged by its pose alone, as before. |

Each drive of an agent mission now takes 2 to 4 s longer, for the scans.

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
- **In the 18-trial benchmark it is the leading suspect for 11 of 18 passing** (2026-12-21,
  [README](../README.md#run-of-2026-12-21-the-18-trials-on-the-current-code-11-of-18)): 5 of the 7 failed missions were
  paused with "the lidar does not match the map" (52 to 54% against the 55% limit), and at the dock the check itself
  answered 52%. The 2 of 24 false pauses above were measured on a route with nothing but the walls; the benchmark scene
  has six objects and two tag boards that are not on the map. The check was not switched off for a comparison run, so the
  share it explains is not measured. The limit is the owner's to change.
- **It stops more than strictly needed.** After a 0.5 m move AMCL often recovers by itself; 7 of those 9 now pause.
- It detects, it does not recover. A person still has to tell the robot where it is, or a tag has to.
- Simulation, one map, a clean lidar. The limits must be measured again on the real robot and on any other map. A place
  with much that is not on the map (pallets, people) will score lower.
- The check is only as good as the gateway being up: with no answer from it, an agent or Navigator drive is judged by
  its pose alone (when no service is offered), or refused (when the service is offered and does not answer in 10 s).
- The `no robot pose after the goal` failures in the table above were a separate bug, fixed afterwards: AMCL publishes
  only when the robot moves, and is now asked for a pose. Rerun with the fix: 17 of 18 drives to the six goals done
  (the other one aborted in Nav2), all 9 controls done, all 54 moves paused, no stop marked done in the wrong place.

## Results for agent missions

The real agent robot (`RobotExecutor`) and the gateway's executor in one simulator, one drive from the dock to
(1.0, 0.0), the robot moved before the drive (standing) or after 1.5 m of it (driving). One trial per move, so these
are 12 trials, not a rate. `scripts/dev/agent_arrival_probe.py`; data in `benchmark/agent-arrival-check-2026-12-18/`.

| The robot was moved (12 trials) | Check off (before) | Check on (after) |
|---|---|---|
| **Reported arrived, robot 0.7 to 7.9 m from the goal** | **9** | **0** |
| Reported arrived, robot within 0.5 m | 3 | 1 |
| Refused, mission stopped, reason given | 0 | 10 |
| Not run (Gazebo did not move the robot) | 0 | 1 |

One of the 10 refusals was a false alarm: after the 0.5 m move during the drive the robot was 0.25 m from the goal.
Of 6 untouched drives to six goals, 1 was refused (fit 48%, robot 0.25 m from the goal), the same kind of false alarm as
for planned missions. The Navigator tab is not in this table: its goals need the vision model, which the isolated
simulator does not have. Its decision code is tested with stubbed ROS (`test_navigator_arrival.py`), and the service
it calls is the one measured here.

## Run it again

```bash
KIDNAP_CODE=src/vlm_nav scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl standing straight driving
KIDNAP_CODE=src/vlm_nav REPEATS=3 scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl healthy
```

Agent missions (about 20 minutes a run; `VLM_SCAN_CHECK=0` gives the baseline):

```bash
PROBE=agent_arrival_probe.py KIDNAP_CODE=src/vlm_nav scripts/dev/kidnapped_robot.sh /tmp/agent.jsonl healthy
PROBE=agent_arrival_probe.py KIDNAP_CODE=src/vlm_nav scripts/dev/kidnapped_robot.sh /tmp/agent.jsonl standing driving
```

The trials behind this page: `benchmark/scan-map-check-2026-12-16/trials.jsonl`. In one repeat Nav2 aborted all seven
mid-drive trials before the robot moved, the control included; those seven were run again on a fresh stack.
