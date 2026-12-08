# The agent's safety monitor

What stands between the vision-language model and the robot's motion (plan task 28-G.4, written 2026-12-04 from the
code). It describes a **simulation project**. It is not a certified safety function, nothing here meets or claims
ISO 3691-4 or ISO 10218, and none of it has run on a physical robot. The statement and the comparison with those
standards are in [safety.md](safety.md). Added later: the manual takeover ([manual_drive_design.md](manual_drive_design.md)) publishes
velocity directly like the back-out, so it also bypasses the Nav2 collision monitor; it has its own caps, a lidar block and a deadman.

## What the model can do

The model answers with one JSON action per step. It never sends velocities or coordinates.

| Check | Where | A refused request |
|---|---|---|
| The action is one of nine, with exactly its arguments | `agent_actions.parse_action` | goes back to the model with a reason code |
| The action is allowed by the operating envelope | `agent_loop` | same |
| A zone or landmark named in the action exists, and the zone is in the envelope | `agent_actions`, `agent_loop` | same |
| A mission goal does not end in a zone outside the envelope | `mission_service.plan_agent` | the mission fails before approval |
| A drive goal lies inside the envelope area, whoever asked for it | `robot_agent.navigate` | the drive is not started |
| The operator approved the goal | gateway | the agent does not run |
| With per-action approval on, the operator approved this action | `agent_loop`, `action_approval` | the action is not run and the mission pauses |

## The operating envelope

`config/envelope.yaml` ([agent_limits.md](agent_limits.md)). The agent bridge does not start without a valid one that
fits the zones and the Nav2 speeds. Speeds are compared at start only. It bounds steps, mission time, time per
search, repeats, and corrections.

## The stop path

1. **Stop** on the mission page (or `POST /api/missions/<id>/stop`) needs a logged-in session on the local network.
   A login lasts 30 minutes, but one that was valid when a run began stays valid until the run ends.
2. The gateway pauses the mission and calls the agent bridge, also when the mission record refuses the stop.
3. The bridge sets the robot's stop flag without waiting for the current motion, and cancels the Nav2 drive or spin.
   A goal accepted while the stop arrived is cancelled as soon as it is accepted.
4. While the flag is set the robot starts no drive, spin, or back-out, and the agent loop ends at its next step.
   The flag is cleared only when a new agent run starts.

Measured in simulation on 2026-12-04, from the call to the agent bridge: a drive at 0.20 m/s halted after 0.43 to
0.54 s and 0.05 to 0.07 m (8 trials); a spin after 0.67 and 0.72 s (2 trials).

## Per-action approval (optional, task 28-G.5)

Off by default and chosen when a mission is created. Every action of the agent, every drive the agent loop adds to
one, and every drive the robot wants during a `look` (`view_drive`) waits for **Approve** or **Deny**; `finish`,
`stop`, and `ask_user` start nothing and are not asked. It is **not an approval of every motion**: the turns inside an
approved look, and recoveries inside an approved drive, are not asked.

For a drive inside a look the robot waits mid-look: the gateway reads the request through the agent bridge and answers
it. With no answer the robot does not drive; after 5.5 minutes of silence it also ends the look. A bridge or robot
that cannot ask makes the run stop before it starts.

- Deny, or 5 minutes without an answer, runs nothing and pauses the mission.
- Each answer names one waiting action, so a late or repeated answer cannot approve another one.
- **Approve all remaining** covers the rest of that run only. A run started after a pause asks again.
- Stop releases a waiting action without running it, and wins over an approval that arrives with it.
- Waiting does not count against the mission time or the search time limit.

## Obstacle protection during motion

- **Nav2 drives and spins** use the costmaps (static map, lidar, and the depth layer for low obstacles). Their
  velocity commands pass the velocity smoother and the collision monitor, which uses the lidar only.
- **The back-out** publishes velocity directly and so **bypasses the smoother and the collision monitor**. Its own
  limits:
  - only after a drive that was rejected or aborted while the robot moved less than 0.3 m, once per mission;
  - straight, at 0.05 m/s, at most 1 m and 30 s;
  - stops for a lidar return within 0.2 m ahead of it, for closing on something beside it, for a marked low obstacle
    with 0.05 m of free travel left, for wheel slip (then tries the other side once), for the search time limit, and
    for Stop.

## Watchdogs (task 32-W.1, [watchdog_design.md](watchdog_design.md))

Added 2026-12-05, with unit tests and one drive of each kind in simulation: commands cut, stopped after 0.64 s and
0.11 m; gateway paused, 3.49 s and 0.63 m; agent bridge ended, 1.01 s and 0.18 m.

- **Base:** the simulated base listens only to a node in the simulation container that relays `/cmd_vel`. A moving
  command with nothing after it for 0.5 s is followed by zero. Before this, the base was measured to keep driving.
- **Gateway lease:** during an agent run the gateway renews a lease on the agent bridge every second. After 3 s
  without it the bridge stops the robot as Stop does, and the mission log says so.
- **Dead bridge:** if the agent bridge exits after it started serving, the application shuts down and its container
  restarts.
- **After a restart:** if the application starts while the robot is more than 0.3 m or 0.3 rad from its start pose,
  missions and motion are refused until the operator confirms the position on the mission page, or the whole stack is
  restarted (32-W.3; tested once in simulation, 4.7 m from home).

## Time limits

Each search action ends after 3 minutes; a drive or spin waits at most 120 s for its result; a mission ends after 40
steps or 40 minutes. A model call already in progress is not interrupted.

## Known gaps

| Gap | Consequence | Plan |
|---|---|---|
| The turns inside an approved `look` are not asked | The robot turns through the headings, and toward a possible target | accepted (2026-12-05) |
| Per-action approval does not cover what happens inside an approved drive | Nav2 recoveries and the back-out run without asking | none |
| Per-action approval is enforced in the gateway's agent loop, not on the robot | Whoever holds the agent token can command the bridge directly | none |
| Answers are recorded in the mission's event log, which lives in the gateway's memory | They are lost at a restart unless the debug bundle was downloaded | 23.1 |
| A restart of the gateway ends every login and forgets the run | Stop needs a new login, and the earlier mission can no longer be addressed by the new gateway | none |
| A login that was valid when a run began lasts as long as that run, used or not | An unattended device stays able to command the robot until the run ends | accepted (2026-12-04) |
| After an application restart away from home, the map position stays wrong | The robot refuses to move, but only the operator can tell whether to confirm; a wrong confirmation lets it act on wrong positions | none |
| Nav2 now waits without limit for its first transforms | If a transform never arrives, bring-up does not fail: the robot stays not ready until it does or the stack is restarted | none |
| Goals sent to Nav2 directly (RViz) skip the start position check | They use the unconfirmed position | none |
| The watchdog stop times come from one drive each, at 0.20 m/s in open floor | They are not a bound | none |
| If the base watchdog node dies, the base gets no new command | It may keep the last one; the simulation shuts down with the node | none |
| A controller that keeps publishing a wrong command passes the watchdogs | The robot follows it | none |
| The gateway lease covers agent runs only | Fixed-route missions and the navigator page have the base watchdog alone | none |
| Stop depends on the gateway, the bridge, and ROS being alive | No independent or hardware emergency stop | not planned (hardware) |
| Low obstacles are known only where the camera has looked | One behind the robot that was never in view is unseen | none |
| Speeds are checked at start only | A Nav2 parameter changed while running is not detected | none |
| Fixed-route missions and the navigator page are outside the agent checks | Their own validation applies, not this envelope | none |
| Stop during a back-out has no measured latency | Only the code path and unit tests cover it | none |
