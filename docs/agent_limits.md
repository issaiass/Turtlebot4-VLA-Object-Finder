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
| Action on a stuck state | `ask_user` | Never guess silently |
| Stop | Always allowed | Cancels motion, keeps the state, needs no model call |

## Success criteria per mission type

- **find X:** a validated detection of X is stored as a landmark (pose, label, photo).
- **find X related to Y:** a detection of X within 1.0 m of landmark Y (geometric check).
- **go to landmark:** the robot reaches the landmark pose within the Nav2 goal tolerance.
- **rotate:** the spin action reports success and the robot is stationary.
- **finish:** every step of the instruction has its success criterion met. "Found something"
  alone is not finish when the instruction names more steps.

## Decisions (approved 2026-11-26)

Approved as written, including the 3-minute search budget.

