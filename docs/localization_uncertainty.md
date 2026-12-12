# Localization uncertainty (plan tasks 33-U.1 to 33-U.3)

One number says how far the pose in use may be from the truth, and the localization health flag (30-L) uses it.
Code: `src/vlm_nav/vlm_nav/localization.py` (no ROS import), `ros_executor.py` (publishes), `mission.js` (status pill).
Tests: `src/vlm_nav/test/test_localization_uncertainty.py` (14) and `test_localization.py`.

## The value (33-U.1)

`uncertainty_m = hypot(AMCL position spread, distance moved since AMCL last updated)`
`uncertainty_rad = hypot(AMCL heading spread, turn since AMCL last updated)`

- AMCL's spread comes from the covariance it publishes (the particle spread itself is not read).
- The robot drives on AMCL's last pose. While AMCL is silent that pose does not move with the robot, so its error
  grows by the distance the robot moves. That is the second term. A silent AMCL is the failure that stopped the robot
  on 2026-12-10.
- Published as `/vlm_nav/localization_uncertainty_m` (`std_msgs/Float32`, 5 Hz) for plotting, and in the health JSON
  as `uncertainty_m_rad` (1 Hz) together with `level`.
- No value until AMCL and the odometry have both published.

## Levels (33-U.2)

| Level | When | Effect |
|---|---|---|
| ok | none of the below | none |
| uncertain | the value passes 0.4 m, or the robot moved more than 0.15 m, or turned more than 0.25 rad since AMCL updated | status pill turns amber; clears by itself when AMCL catches up; the robot is not stopped |
| lost | the spread rule: the value passes 1.0 m or 0.5 rad. Also the stale and jump rules of 30-L | latched fault; motion refused until the operator confirms the position (as before) |

The spread rule used AMCL's covariance alone. It now uses the combined value, so motion since AMCL's last update
counts. The stale and jump rules are unchanged.

## Where the limits come from

Live recording on 2026-12-12: three legs on the stack (dock to aisle A, to the crossing, back to the dock), 25 m,
1697 samples at 10 Hz, `scripts/dev/localization_drift_probe.py`.

| Measured in normal driving | Largest | Limit set | Margin |
|---|---|---|---|
| Moved between two AMCL updates | 0.071 m | 0.15 m (`WARN_GAP_M`) | 2.1x, and under the 0.25 m goal tolerance |
| Turned between two AMCL updates | 0.117 rad | 0.25 rad (`WARN_TURN_RAD`) | 2.1x |
| The combined position value | 0.287 m (99th percentile 0.254) | 0.4 m (`WARN_M`) | 1.4x |

Also from the same recording: dead reckoning on the wheel odometry alone drifted 0.05 to 0.19 m per metre travelled
and up to 0.46 rad in heading over a leg (AMCL itself is the reference, so this includes AMCL's own error). That is
why a silent AMCL cannot be bridged with odometry yet; the EKF (33-F) is the planned way.

A fixture of the recording (`src/vlm_nav/test/fixtures/localization_normal_drive.json`, every second sample) is
replayed in a test: no warning and no fault. **The limits were set from this drive, so that test is a regression
check, not independent evidence.**

## The early warning (33-U.3)

The test `test_early_warning_comes_before_the_pose_in_use_is_wrong_and_before_the_stale_fault` stops AMCL while the
robot moves at 0.2 m/s. The pose in use is then the stale AMCL pose, so its error equals the distance moved. The
warning rises when that error is 0.16 m, which is under the goal tolerance read from `nav2.yaml` (0.25 m), after 0.8 s;
the stale fault needs 2 s. The model leaves out the executor's callback delay; the live result in the next section
is later than the model and in one of three runs later than the tolerance.

## Live check

2026-12-12, simulation, application rebuilt with the change. `scripts/dev/localization_warning_probe.py` drives the
robot toward aisle A (about 0.2 m/s), freezes AMCL with SIGSTOP after 0.3 m (it stops publishing at once, the robot
keeps moving), records the health flag at 10 Hz, and resumes AMCL two seconds after the fault. The "pose error" is
the distance the robot moved since the freeze, which is how far the stale pose in use is from the truth.

| Run | Warning (`uncertain`) rose | Pose error then | Latched fault (stale rule) | Pose error then |
|---|---|---|---|---|
| 1 | 0.53 s after the freeze | 0.10 m | 2.49 s | 0.30 m |
| 2 | 1.27 s | 0.22 m | 2.31 s | 0.29 m |
| 3 | 1.26 s | 0.26 m | 2.30 s | 0.34 m |

- The warning came 1.0 to 1.9 s before the latched fault in every run.
- In 2 of 3 runs it came before the pose in use passed the 0.25 m goal tolerance. In run 3 it came 0.005 m after.
  **So the early warning is not guaranteed to beat the tolerance; it beats it with a small margin at best.**
- The model in the unit test predicts 0.8 s (error 0.16 m). The live flag was up to 0.5 s later: the flag is
  computed on a 0.2 s timer inside a multi-threaded executor that also handles camera frames, and the probe reads it
  at 10 Hz. I did not retune the 0.15 m limit from three runs: it already sits only 2x above the largest normal gap
  (0.071 m), and a lower limit would warn during normal driving.
- A first attempt at 1 Hz health publishing gave a warning at 1.45 s and 0.275 m, after the tolerance. That is why the
  health topic now publishes at 5 Hz.
- Freezing AMCL is the stall. Deactivating it with `ros2 lifecycle set /amcl deactivate` is not: the Nav2 lifecycle
  manager then tears the whole navigation stack down and restarts it, which stops the robot and resets the monitor.
  The 30-L.4 note that used `deactivate` therefore describes a stack restart as much as an AMCL stall.
- After each run the position was confirmed through the gateway (the fault is latched by design) and the robot was
  driven back to the dock.

## Limits

- The 0.15 m gap rule warns whenever AMCL is more than 0.15 m behind the odometry. A slow AMCL on a loaded machine
  would raise the warning too. That is intended (the pose is lagging), but it means the warning is a symptom, not a
  diagnosis.
- The warning does not slow or stop the robot; only the latched fault does. Slowing on a warning is a later choice.
- The thresholds rest on one recording of three legs in one map. Measure again on more runs and on the second map.
- The particle spread is not used; the covariance stands in for it.
