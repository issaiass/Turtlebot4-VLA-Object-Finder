# Agent operating limits (epic 0, story 0.1)

Status: **approved by the owner (2026-11-26).** Each value is a starting point and is
enforced in code once approved. The agent stops at the first limit it reaches.

| Limit | Default | Reason |
|---|---|---|
| Steps per mission | 40 | Bounds the reasoning loop; each step is one model call and one action |
| Time per mission | 40 min (raised from 20 on 2026-11-27: eight-heading looks need the time to cover the warehouse) | Operator expectation for a warehouse run |
| Time per search | 3 min, enforced since 2026-12-04. A search is one `look` (with any drive made for a better view) or one `search_step`. At the limit its drive or turn is cancelled, the step is journalled as `TASK_SEARCH_TIMEOUT`, and the agent chooses its next action | The current navigator uses 15 min; the agent uses less per search and retries |
| Identical action repeats | 3 | Stops a loop of the same action |
| Corrections per failed step | 2 | Then the agent asks the operator |
| Wait for approval of an action | 5 min, only in missions with per-action approval (2026-12-05) | Silence never approves; the mission pauses |
| Action on a stuck state | `ask_user` | Never guess silently |
| Stop | Always allowed | Cancels motion, keeps the state, needs no model call |

## Operating envelope (task 28-G.3, 2026-12-04)

The limits are read from `src/vlm_nav_bringup/config/envelope.yaml` when the agent starts: allowed zones, the area
drive goals must lie in, speed limits, allowed actions, and the step, time, search, repeat, and correction limits.

- The agent bridge does not start if the file is missing or invalid, if a zone is missing or outside the area, or if
  `nav2.yaml` allows a higher speed than the envelope. It prints `AGENT REFUSES TO RUN` and the reason. The navigator
  page and its single instructions are not the agent and keep working.
- The file can tighten the approved limits below but not raise them. Unknown keys are refused.
- While running, the agent loop refuses an action outside the list, and the robot refuses a drive goal outside the
  area. Speeds are checked at start only: a Nav2 parameter changed on a running system is not detected.
- It also holds the base's acceleration limits (0.4 m/s^2 and 0.6 rad/s^2, measured: [identification.md](identification.md)); the agent does not run if the Nav2 velocity smoother asks for more.
- The three depth tools (`measure_distance`, `check_clearance`, `query_3d_map`, plan 10.4) are read-only and are not in
  `envelope.yaml`, so by default the agent cannot use them. Listing them is a change to the approved actions and needs the owner's decision
  ([depth_tools.md](depth_tools.md)). Do not list them yet: with them on, `yellow-box-far` passed 3 of 10 trials against 9 of 10 off (2026-12-14), cause not found.
- The application container's memory limit (`APPLICATION_MEMORY`) is 2 GiB since 2026-12-14; at 1 GiB the agent bridge was killed during missions.
- Fixed-route missions do not use the agent and are not covered by this file.
- All checks and their gaps: [safety_monitor.md](safety_monitor.md).

## Success criteria per mission type

- **find X:** a validated detection of X is stored as a landmark (pose, label, photo).
- **find X related to Y:** a detection of X within 1.0 m of landmark Y (geometric check).
- **go to landmark:** the robot reaches the landmark pose within the Nav2 goal tolerance.
- **rotate:** the spin action reports success and the robot is stationary.
- **finish:** every step of the instruction has its success criterion met. "Found something"
  alone is not finish when the instruction names more steps.

## Decisions (approved 2026-11-26)

Approved as written, including the 3-minute search budget.

