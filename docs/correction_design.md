# Design: running an approved correction at a safe point (plan tasks 22-H.3 to 22-H.5)

Status: the owner accepted the three recommended decisions on 2026-12-07. Built and tested on the mock world: steps 1 to 3
and the journal and events of step 4 (22-H.1 to 22-H.5). Not built: the simulator run and the page card (24-M.2).

## Problem

The operator can now type "skip stop 2", "go to the dock" or "go home" for a running or paused mission, and the gateway
turns it into one typed proposal. The proposal is only stored. To finish section 22 the system must let the operator
approve or deny it, and run an approved one **without cancelling a goal in flight** and **without a second path to the
robot** that skips the checks the agent already has (operating envelope, stop, budgets, journal).

## What exists today (read from the code)

| Piece | Where | Why it matters here |
|---|---|---|
| Agent loop: one action per step, `for step in range(...)` | `agent_loop.py` `_steps` | The top of each step is a natural safe point: the last action has finished, no Nav2 goal is in flight. |
| Actions go through `parse_action` and the envelope check | `agent_loop.py` `_decide` | A correction must use the same checks, so it cannot do more than the model can. |
| `goto_zone` is already an agent action | `agent_loop.py` `_perform` | "go to a zone" needs no new motion code. |
| Per-action approval gate | `agent_loop.py` `_require`, `action_approval.py` | The operator's approval of a correction is a stronger, earlier approval of the same action. |
| Stop | `executor.request_stop()`, `service.stop` | Pauses the mission at any time; unaffected by a waiting proposal. |
| Route missions: a `for stop in mission.stops` loop | `mission_service.py` `run` | Between two stops is the safe point there. Route missions exist only in mock mode. |
| A loop that ends with a status other than done or stopped | `mission_service._run_agent` | The mission goes to PAUSED and can be resumed or ended. |
| "Home" for agents | a zone whose name has a home word ("home dock"), `agent_goal.HOME_ZONE_WORDS` | The agent executor has `zone(name)` and `navigate(target)`, no `go_home`. |

## The safe point

**Agent missions:** the top of each step in `AgentLoop._steps`, after the stop and time checks and before the model is
asked. **Route missions:** the top of each stop in `MissionService.run`.

An action in flight is never cancelled. The cost: a correction waits until the current action ends, which can be a
long search (up to the 3-minute search limit per action, and a mission has up to 40 steps). For an urgent change the
operator uses STOP, which already works at any moment. The page must say "waits for the robot's current action".

## Life of a correction

```mermaid
stateDiagram-v2
    [*] --> proposed: POST correction (22-H.1, built)
    proposed --> proposed: a new proposal replaces it
    proposed --> approved: Approve (22-H.3)
    proposed --> denied: Deny (22-H.3)
    approved --> executing: safe point reached (22-H.4)
    executing --> done: the action succeeded
    executing --> failed: the action failed or the envelope refused it
    approved --> expired: not reached within 5 minutes
    proposed --> cleared: mission ended or cancelled
    approved --> cleared: mission ended or cancelled
```

- One correction at a time: a proposal and an approved correction share one slot. A new proposal replaces a proposal
  that still waits; it is refused with `MISSION_STATE_INVALID` while an approved one waits to run.
- **Stop does not clear it.** Stop, then "skip stop 2", then Approve, then Resume is the main use of a paused
  correction. It runs at the first safe point after Resume.
- **It expires after 5 minutes** without being reached (journaled `expired`), so a stale approval cannot move the robot
  much later. **End mission** and a finished mission clear it.
- Approve and Deny name the proposal's id. An answer for an id that is no longer current is refused (the same rule as
  `answer_action`).

## What each action does

| Action | Agent mission (live) | Route mission (mock mode) |
|---|---|---|
| `goto_zone(zone)` | The next step is `goto_zone(zone)` instead of a model choice. The model resumes the original goal from there. | A stop at that zone is inserted next and gets the normal checks. |
| `return_home` | Drive to the home zone, then end the run with status `corrected`: the mission goes to PAUSED, with the landmarks kept, and can be resumed or ended. | Skip the remaining stops, go home, move to REPORTING as today. |
| `skip_stop(stop_id)` | Refused at proposal time (no stops). | The stop is marked `skipped` and the loop goes on. |

For `return_home` on an agent mission, the proposal needs the name of the home zone. It is the first zone of the
current zone list whose words include one of `HOME_ZONE_WORDS`. With none, `return_home` is refused with
`TOOL_ARG_OUT_OF_BOUNDS` ("no zone is marked as home").

## How it reaches the loop

```mermaid
flowchart LR
    P[page: Approve] --> G[gateway route] --> S[MissionService: approved slot]
    S -->|take_correction| L[AgentLoop step top]
    L -->|same checks as a model action| X[executor: zone, navigate]
    L -->|journal: executing, result| J[(journal)]
```

- `MissionService.take_correction(mission_id)` returns the approved correction and empties the slot, under a lock, or
  returns None. It also drops an expired one (and journals it).
- `AgentLoop` gets one optional callable, `corrections`, next to `approve`. At the top of a step:
  `correction = self.corrections()`. If there is one, the loop builds the `Action` the way `parse_action` does, from
  its typed fields (never from the operator's text), checks it against `self.actions` and `self.zones` (the
  envelope-filtered zones), and then runs it with `_act`. A refusal is logged and journaled as `failed`, and the loop
  goes on with the model's choice. No motion happens on a refusal.
- The repeat counter is reset for a corrected action, since it is not a model loop.
- Not asked again under "approve each action": the operator already approved this exact target and effect on the page,
  with the words of the effect in front of them. (Decision 1 below.)
- The proposal step also filters zones by the envelope (the gateway already has `allowed`), so a zone outside the
  envelope is refused when proposed, not only when run.

## Journal and events (22-H.5)

One journal line per step, source `operator` for the person's input and `agent` or `robot` for what ran:
`correction_message` (built), `correction_proposed` (built), `correction_approved` or `correction_denied`,
`correction_executing`, `correction_result` (done, failed with a reason code, or expired). The event log gets
`correction.proposed` (built), `correction.approved`, `correction.denied`, `correction.executing` and
`correction.result`, so the page can show each state. The journal stores a hash of the words, as for every input.

## Routes (22-H.3)

- `POST /api/missions/<id>/correction/<proposal_id>/approve` and `.../deny`, behind the session, no body.
- Both refused unless that proposal is the current one (`MISSION_STATE_INVALID`).
- Approve is refused if the mission is no longer running or paused.
- No rate limit on Deny. Approve shares the 6 a minute limit of the correction route.
- `GET /api/missions/<id>` already carries `correction`; it gains `status` (`proposed`, `approved`) and `expires_in`.

## Tests (22-H.6 and more)

1. Stop works while a proposal waits and while an approved one waits.
2. A denied proposal causes no motion (the executor is never called).
3. An approved proposal does not run before the safe point: with an action in flight, the executor sees one goal.
4. An approved `goto_zone` is run through `parse_action`: an out-of-envelope zone is refused, with no motion.
5. A correction while idle is refused (built).
6. Expiry: an approved correction left for more than 5 minutes does not run, and is journaled.
7. Resume after Stop runs the approved correction first.
8. Under "approve each action", the corrected action is not asked a second time, and a non-corrected action still is.
9. `return_home` ends the agent run PAUSED with the landmarks kept.
10. Route mission: `skip_stop` marks the stop `skipped` and the route goes on; `return_home` reaches REPORTING.
11. Integration on the mock warehouse through the gateway: propose, approve, see the robot go to the zone.

## What this does not do

- It does not interrupt a long action. STOP does that.
- It does not let the operator's words reach the robot: only the three typed actions and their validated arguments.
- It does not add voice (22-H.7, optional, under push to talk).
- It does not change what the agent decides after the correction; it resumes the original goal.
- A correction on the live robot is verified in simulation only, like the rest of this project.

## Risks

| Risk | Handling |
|---|---|
| A corrected `goto_zone` drives past a target the agent had a pending sighting for | The agent keeps `pending` and `candidates`; a look from the new place may confirm or drop them. Same as any move the model makes. |
| The operator approves, then walks away | The 5-minute expiry. |
| Two browsers answer one proposal | The id check: the second answer is refused. |
| A correction races with the end of the run | The loop ends; the slot is cleared at the end of the run and journaled `cleared`. |
| The mock executor and the robot differ | Tests 3, 4 and 11 run on the mock warehouse; a simulator run is part of "done when". |

## Decisions for the owner (all three accepted as recommended, 2026-12-07)

1. **A corrected action is not asked a second time under "approve each action".** I recommend it: the page already shows
   the exact effect. The alternative asks twice, which is safer and slower.
2. **An approved correction survives Stop and runs after Resume** (expiring after 5 minutes). The alternative clears it
   on Stop, which is simpler but removes the "stop, correct, resume" use.
3. **`return_home` on an agent mission pauses the mission**, with the targets not found, instead of ending it as done.
   I recommend it: the mission did not meet its goal, and the operator can resume or end it.

## Steps

1. 22-H.3: the approve and deny routes, the `status` and `expires_in` fields, the slot, the expiry (unit tests).
2. 22-H.4, route missions first: `take_correction` in `MissionService.run`; tests 1 to 3, 5, 6, 10.
3. 22-H.4, agent missions: `corrections` in `AgentLoop`, the `corrected` status in `_run_agent`; tests 4, 7 to 9.
4. 22-H.5: the remaining journal and event entries.
5. Mock-warehouse integration test through the gateway (test 11), then the simulator run for "done when".
6. 24-M.2: the correction card on the page, with Approve and Deny and the waiting-for-action note.
