# Design: manual takeover with a deadman (plan tasks 32-D.1 and 32-D.2)

Status: built and tested 2026-12-08 on mock robots and in a browser, and driven on the simulator (see validation.md).

## Goal

The robot works on its own. The operator can take over and drive by hand, and the robot must never keep driving
because the person let go, closed the page, lost the network or the browser missed a release event.

## Rules

1. **Autonomy stays the default.** There is no drive pad until the operator presses *Take over*.
2. **Taking over is a Stop.** It pauses a running mission, cancels any goal in flight and tells a running agent loop to
   end. It is refused (409) while the agent run is still winding down or the robot still moves. The mission stays
   paused after control is given back; only *Resume* restarts autonomy.
3. **Operator only.** Every `POST /api/manual/*` passes the role check of section 27.1: a reviewer gets 403.
4. **The deadman is on the robot.** The page sends a heartbeat every 0.2 s while a button or arrow key is held. The
   robot side (`ManualDrive`, driven by a 10 Hz timer in `robot_agent.py`) publishes zero velocity when the newest
   heartbeat is older than 0.5 s. A held button alone is never trusted; no heartbeat means no motion.
5. **Low caps.** 0.15 m/s forward or back and 0.5 rad/s turning. A heartbeat carries a share of the cap (-1 to 1); the
   robot multiplies it, so a bad or hostile value cannot ask for more than the cap.
6. **Obstacle block.** Forward motion is zero when the lidar's nearest return in front (or the depth layer's low
   obstacle clearance) is 0.35 m or less, or unknown; the same for reverse and the rear. Turning is allowed. There is no
   path planning: the operator watches the camera.
7. **It ends by itself** after 2 minutes without heartbeats, and on any Stop (page STOP, gateway lease loss, role
   change). Ending publishes one zero.
8. **Record.** `manual_takeover_start` and `manual_takeover_end` go to the journal and the audit log. Heartbeats are
   not audited (five a second); their route is listed in `UNAUDITED_ROUTES`.

## Pieces

| Piece | File | Role |
|---|---|---|
| Takeover state, caps, deadman, block | `vlm_nav/manual_drive.py` | Pure logic, unit-tested |
| Control timer, start refusal while moving, stop hook | `vlm_nav/robot_agent.py` | Publishes `/cmd_vel` only while a takeover is active, plus one zero when it ends |
| Bridge routes | `vlm_nav/agent_bridge.py` | `/manual/start`, `/manual/drive`, `/manual/end`, `/manual/state` (token protected) |
| Client | `vlm_nav/agent_client.py` | `manual_*` calls |
| Gateway routes | `vlm_nav/gateway.py` | `/api/manual/start`, `/drive`, `/end`, GET `/api/manual` |
| Page | `static/manualdrive.js`, Mission tab card | Take over, hold-to-drive pad and arrow keys, give control back |

## What the page does to let go

`pointerup`, `pointercancel`, `lostpointercapture`, `pointerleave`, any arrow key up, window blur, a hidden tab and
`pagehide` all end the hold and stop the heartbeat. The robot-side timeout covers everything the page cannot report.

## Risks

| Risk | Handling |
|---|---|
| Manual drive bypasses Nav2 and the agent's checks | Low caps, lidar and depth-layer block, deadman, operator only, audit |
| Something the lidar cannot see (a person's legs below the scan plane, a glass wall) | Not covered. The operator watches the camera. Same limit as the back-out. |
| A reloaded page forgets the takeover | The page reads `/api/manual` and shows the pad again, so control can be given back |
| Two operators | One takeover state; the last heartbeat wins. Roles are per PIN, not per person. |
| `/cmd_vel` also used by Nav2 | Nav2 is idle (goal cancelled, mission paused); the timer publishes only while a takeover is active |

## Not done

- A drive on the real robot. On the simulator the takeover, the cap and the deadman were measured (about 1.0 s from a closed page to zero speed, 0.5 s of it the timeout).
- The lidar block with a real obstacle.
- The hardware base watchdog (`base_watchdog.py`) is a second, independent stop on real hardware; it was not changed.
- Speed caps are constants; they are not read from the operating envelope yet.
