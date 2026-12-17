# The kidnapped robot (plan 37-K)

What happens when the robot is moved and the localization is not told: someone picks it up, or it is pushed. Measured
2026-12-16 in simulation. **The short answer: the health monitor catches a third of the cases, none of the ones that
happen in the middle of a drive, and in 16 of 54 trials the mission marked its stop done with the robot somewhere else.**

## How it was measured

- `scripts/dev/kidnapped_robot.py` moves the robot with Gazebo's `set_pose` and publishes nothing to the localization.
- Gazebo and the full navigation stack run together in a throwaway container with no network
  (`scripts/dev/kidnapped_robot.sh`). The workshop stack and its robot are not touched.
- Missions run through the real `MissionService` and `RosExecutor`: one stop (central crossing, about 4 m away), no
  labels, so no model is involved. The true pose is Gazebo's.
- Three ways of being moved:
  - **standing**: moved at the dock facing away from the stop, 15 s idle, then the mission starts (it begins with a turn);
  - **straight**: the same but already facing the stop, so no turn first. The tag localizer is paused, or it would see tag 0;
  - **driving**: moved after the robot has driven 1.5 m of the mission.
- Each was run with no move (control) and six moves, three times over: 63 trials.

## Detection

All 9 controls reached the stop and raised nothing. The 54 trials with a move:

| Outcome | Standing | Straight | Driving | Total |
|---|---|---|---|---|
| Health fault, robot stopped, mission paused | 9 | 9 | 0 | **18** |
| Stop marked done, robot within 0.5 m of it (AMCL recovered by itself) | 5 | 6 | 3 | **14** |
| **Stop marked done, robot more than 0.5 m away, no fault** | 3 | 2 | 11 | **16** |
| Paused with the stop unreachable, no health fault | 1 | 1 | 3 | **5** |
| Mission left in `running` (defect 1 below) | 0 | 0 | 1 | **1** |
| Trials | 18 | 18 | 18 | 54 |

The same trials by move (9 each):

| Move | Fault | Done, right place | Done, wrong place | Unreachable | Left running |
|---|---|---|---|---|---|
| 0.5 m | 0 | 8 | 0 | 1 | 0 |
| 1 m | 3 | 4 | 2 | 0 | 0 |
| 2 m | 5 | 0 | 3 | 1 | 0 |
| 90 degrees | 4 | 2 | 1 | 1 | 1 |
| 180 degrees | 1 | 0 | 7 | 1 | 0 |
| 2 m and 90 degrees | 5 | 0 | 3 | 1 | 0 |

- In the wrong-place trials the robot was 0.77 to 8.08 m from the stop (14 of the 16 were over 2.5 m), while AMCL put it
  at the stop.
- **Nothing was detected while the robot stood still**, in any trial. A fault needs the robot to move first.
- When a fault was raised it took 7.4 to 47.2 s (median 29 s), and the robot drove up to 4.9 m on the wrong pose before
  it. After the fault it moved at most 0.07 m: the stop itself works.

## Why

All three rules in `localization.py` compare AMCL with the wheel odometry. A move from outside changes neither. The
rules fire only if AMCL later jumps or its spread grows. When the scan at the new place fits the map reasonably well,
and the warehouse has a lot of places that look alike, AMCL stays confident and nothing disagrees. The arrival check in
`RosExecutor.navigate` compares the stop with the AMCL pose too, so it agrees as well.

## Recovery

**AprilTag sighting.** Robot moved to 2 m in front of tag 0, facing it, with AMCL believing it is elsewhere:

| AMCL error | Recovered to under 0.25 m | Time |
|---|---|---|
| 0.5 m | 2 of 2 | 1.6 and 2.6 s |
| 1.0 m | 2 of 2 | 1.7 s |
| 1.4 m | 2 of 2 | 1.6 s |
| 2.0 m | 0 of 2 | refused |
| 3.0 m | 0 of 2 | refused |

This is the `MAX_JUMP_M = 1.5` rule of the tag localizer doing what it was written to do. The tag is read and then
discarded, because a large disagreement is assumed to be a misplaced tag.

**Global relocalization.** `/reinitialize_global_localization`, then turning in place for up to 90 s, at six places,
twice each: **1 of 12 recovered** (in 71 s). The other 11 ended 9.9 to 23.3 m from the truth with AMCL reporting a
spread of 0.16 to 0.67 m, that is, confident and wrong. It should not be used as an automatic recovery here.

## Defects found on the way

This task was the measurement. Both were fixed afterwards.

1. **Fixed (2026-12-16): a drive longer than 120 s left the mission in `running` and the Nav2 goal alive.**
   `RosExecutor._wait_goal` raised on `ACTION_TIMEOUT` without cancelling the goal, and `gateway._run_safely` swallowed
   the `RejectedInput`. The goal is now cancelled and the mission pauses (`test_goal_timeout.py`). It did not need a
   kidnapping, only a slow drive.
2. **Fixed (2026-12-17): a failed stop could show the previous drive's reason.** `RosExecutor.navigate` cleared
   `last_navigate_fault` and `last_navigate_refusal` at the start but not `last_navigate_note`. It now clears it, and
   the three failures that had no note (Nav2 not ready, goal not accepted, drive ended with a failure status) say what
   happened (`test_arrival_pose.py`).

## What would close the gap

The first was built and measured afterwards: [scan_map_check.md](scan_map_check.md). The others are proposals.

1. Score the live scan against the map at the AMCL pose, before a stop is marked done and while driving. This is
   independent of the odometry, which is what the current rules lack.
2. Treat a clean tag sighting that is rejected for distance as a reason to pause and ask the operator. Today it is a log line.
3. On a real robot, the Create 3's wheel-drop and cliff sensors report being picked up directly.

## Limits

- Simulation, one map, one route of about 4 m, one direction for the translations, three repeats per cell. Read the
  counts as "this happens often", not as rates.
- Trials run in sequence on one stack per repeat. In the first session, Nav2 aborted every goal that came after the
  relocalization trials; those mission trials were discarded and the repeats were run on fresh stacks. The cause was
  not investigated.
- Global relocalization was tried with turning in place only. Driving while relocalizing may do better.
- Tag recovery was measured with the tag already in view. Searching for a tag was not tested.

## Run it

```bash
scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl standing straight driving   # about 25 minutes
scripts/dev/kidnapped_robot.sh /tmp/trials.jsonl global tags
```

The trials behind this page: `benchmark/kidnapped-robot-2026-12-16/trials.jsonl` (63 mission trials, 12 relocalization,
10 tag). Trials from the first session have no `raised` field, and their `note` can be stale (defect 2).
