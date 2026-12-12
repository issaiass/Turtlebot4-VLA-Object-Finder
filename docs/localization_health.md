# Localization health (plan 30-L, 2026-12-10)

The robot drives on the map pose AMCL gives. This monitor checks AMCL against the wheel odometry and stops the robot when they disagree. It was built after the stall found on 2026-12-10: AMCL stopped publishing while the robot kept moving, and the stop check had to work from a stale pose.

## What it does

Code: `src/vlm_nav/vlm_nav/localization.py` (rules, no ROS import), `ros_executor.py` (feeds it, refuses motion, publishes the flag), `mission_service.py` (pauses the mission).

Three rules, checked while the robot moves:

| Rule | Fires when | Limit | Why |
|---|---|---|---|
| stale | AMCL has not published for `STALE_S` while the odometry moved more than `MOVED_M` or turned more than `TURNED_RAD` since AMCL's last update | 2.0 s; 0.2 m; 0.3 rad | the 2026-12-10 stall |
| jump | AMCL moved more than `JUMP_M` between two updates less than `CONSECUTIVE_S` apart, while the odometry moved less than `JUMP_ODOM_M` | 0.5 m; 0.1 m; 2.0 s | AMCL pose that does not match the motion |
| spread | AMCL's covariance gives a position spread above `SPREAD_M` or a heading spread above `YAW_SPREAD_RAD` | 1.0 m; 0.5 rad | AMCL is unsure of its pose |

Behaviour:

- **Latched.** A fault stays until the operator confirms the position (`POST /api/position/confirm`). The confirmation restarts the baselines, so a fault that is still there trips again within 2 s.
- **Refuses motion.** `navigate` checks the monitor before it sends a goal, and again while the goal runs. On a fault it cancels the goal.
- **A failed goal waits for the verdict.** Nav2 can fail the goal before the stale rule has its 2 s. A failed goal therefore waits up to `STALE_S + 0.5 s` for the verdict, so a stall is not recorded as an unreachable stop.
- **Publishes the flag.** `/vlm_nav/localization_health` (JSON, 5 Hz since 33-U; 1 Hz before): `healthy`, `fault`, `amcl_age_s`, `spread_m_rad`. The monitor runs its rules on each publish, so a stall shows while the robot is idle.
- **Mission.** A localization fault pauses the mission. The stop is not failed: it stays `pending`, and Resume visits it again. The journal records `LOCALIZATION_LOST` (reason code, source `robot`).
- **Recovery is by the operator.** The design stops and asks. It does not spin or re-localise by itself. That is the choice 30-L.2 allowed.

## Measurements

- **Standing still** (2026-12-10): AMCL covariance gives spread 0.29 m and 0.24 rad.
- **Normal drive, home to dock** (about 3 m, 53 reports): no fault. Largest spread while moving 0.317 m and 0.179 rad, so the limits 1.0 m and 0.5 rad leave about 3x headroom.
- The `amcl_age_s` value grows while the robot is still. That is expected: AMCL does not publish without motion, and the stale rule ignores still time.

## Live tests

1. **Normal drive, no fault injected.** 53 reports, 0 unhealthy. Mission done.
2. **Forced fault (30-L.4).** During a drive to the dock, AMCL was deactivated with `ros2 lifecycle set /amcl deactivate`.
   - The flag went unhealthy about 2 s later: `AMCL has not updated for 2.1 s while the robot moved 0.00 m and turned 26 degrees`. The robot had been turning in place when AMCL stopped, so the turn rule fired. The wording "moved 0.00 m" is accurate for that case.
   - The robot stopped (odometry did not change over 4 s).
   - The mission paused: stop 1 `pending`, journal entry `LOCALIZATION_LOST`, source `robot`.
3. **Recovery.** AMCL was reactivated, seeded at the robot's pose, and the position confirmed. The flag went healthy. Resume ran the stop again, the stop was reached, and the mission finished (stop 1 done at 13:48:27).

**How the seed was chosen in test 3.** The robot's pose came from the simulator's ground truth through a fixed transform (rotation 1.527 rad, offset from the home pose). The transform matched 215 recorded pairs with a median residual of 0.06 m. This was a test setup only. In a real run the operator would check the position.

## Not covered yet

- The jump rule is covered by unit tests only. A live jump needs a deliberate map error.
- The thresholds rest on two drives. Measure again on more runs and on the second map before relying on them.
- No spin or re-localise recovery; the operator decides (30-L.2 option "stop and ask").
- The flag is not on the web page yet; the journal and the rejected-inputs panel show the reason.
- Particle spread is not read; AMCL's published covariance stands in for it. 33-U (`docs/localization_uncertainty.md`) now adds the motion since AMCL's last update to it and a warning level before the fault.
- The 30-L.4 live test deactivated AMCL with the lifecycle command. That makes the Nav2 lifecycle manager restart the whole stack, so it tested more than an AMCL stall; 33-U uses a frozen AMCL process instead.

## Link to section 17 (30-L.3)

The SLAM item in section 17 was closed on 2026-12-06 (scan queue fix); no SLAM issue is open. The AMCL stall of 2026-12-10 is recorded in section 17. Its cause was the frame `base_footprint`, which this robot's TF tree does not have; the fix is `base_link` in `nav2.yaml`. The monitor would have shown the stall: in the forced fault test the flag went unhealthy in about 2 s.
