# EKF sensor fusion (plan tasks 33-F.1 to 33-F.3)

A second pose estimate that fuses wheel odometry, an IMU and the AMCL pose in an extended Kalman filter, compared
with AMCL and with wheel odometry alone against the robot's true pose. By default Nav2 does not use it: AMCL owns
`map -> odom`. A launch switch lets Nav2 steer by it instead; what that does is in [ekf_in_nav2.md](ekf_in_nav2.md).

## What was built (33-F.1)

| Part | File | What it does |
|---|---|---|
| IMU in the simulator | `scripts/runtime/prepare_tb4_assets.py`, `src/vlm_nav_sim/config/bridge.yaml` | The upstream TurtleBot 4 model has an IMU; the generator removed it. It is kept, at 20 Hz, with small Gaussian noise (gyro 0.002 rad/s, accelerometer 0.02 m/s^2, **chosen, not measured**; the upstream noise is 0), and `/imu` is bridged. |
| Ground truth | `bridge.yaml` | The poses of the moving models, as `/ground_truth/poses` (simulation only; nothing in the agent or the gateway reads it). |
| Input relay | `src/vlm_nav/vlm_nav/ekf_inputs.py` | Republishes `/odom`, `/imu`, `/amcl_pose` as `/ekf/*` with covariances that have a floor. |
| Filter | `src/vlm_nav_bringup/config/ekf.yaml`, `navigation.launch.py` | `robot_localization` `ekf_node`, planar, 20 Hz, map frame, **publishes no transform**. Output `/ekf/filtered`. Launch argument `ekf` (default true; not in mapping mode). |
| Scoring | `src/vlm_nav/vlm_nav/fusion_compare.py` | Aligns each estimate and the truth at the first sample, then gives position and heading error per sample and summaries. |
| Probe and runner | `scripts/dev/fusion_probe.py`, `scripts/runtime/fusion_benchmark.py` | Drive the robot, record all four poses at 10 Hz, write the report. |

### Why a relay

`robot_localization` believes the covariance of every message. The simulated odometry and IMU carry none that is
usable, and AMCL's covariance collapses to about 1e-13 while the robot stands still (docs/localization_uncertainty.md),
so the filter would treat AMCL as exact. The relay puts a floor on each source:

| Source | Used for | Assumed spread |
|---|---|---|
| Wheel odometry (`/odom`) | forward speed, sideways speed (zero for this base) and yaw rate (its pose drifts, so it is not used) | 0.05 m/s, 0.05 m/s, 0.1 rad/s |
| IMU (`/imu`) | yaw rate only (its orientation is in the world frame, not the map frame) | 0.01 rad/s |
| AMCL (`/amcl_pose`) | x, y, heading | at least 0.15 m and 0.1 rad |

These numbers say how much the filter should believe each source. They are the main thing to tune and were not
tuned: they are first values.

## Results

2026-12-12, simulation, robot starting exactly at the dock after a simulation restart, EKF settings as in
`ekf.yaml`. Raw numbers: `artifacts/benchmark/ekf-fusion-2026-12-12/ekf_fusion.md` and `.json`. Errors are position
(m) and heading (rad) against the true pose from Gazebo; see Limits for what they leave out.

### 33-F.2: normal driving (one drive: dock, aisle A, crossing, dock; 25 m, 1643 samples)

| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | Max heading (rad) |
|---|---|---|---|---|---|---|
| AMCL | 0.066 | 0.135 | 0.201 | 0.042 | 0.023 | 0.114 |
| EKF | 0.060 | 0.130 | 0.163 | 0.033 | 0.015 | 0.070 |
| Wheel odometry alone | 1.102 | 1.596 | 1.630 | 1.022 | 0.114 | 0.378 |

- **The EKF is about as good as AMCL in normal driving, not clearly better.** Its mean error is 9% lower (0.060 against
  0.066 m) and its heading error is lower (max 0.07 against 0.114 rad), from one drive. A difference this size is
  within what another drive could change. The EKF follows AMCL, so it cannot beat it by much while AMCL is healthy.
- Wheel odometry alone drifts to 1.0 m over 25 m (about 4% of the distance) and 0.38 rad in heading. That is why it
  cannot be used alone, and why the filter's heading is better: the IMU yaw rate carries it between AMCL updates.

### 33-F.3: AMCL frozen for 3.5 s while the robot drives (3 runs, 0.5 m travelled in the freeze, at cruise speed)

| Run | AMCL, stale (m) | EKF (m) | Wheel odometry alone (m) | EKF heading (rad) |
|---|---|---|---|---|
| 1 | 0.581 | 0.038 | 0.259 | 0.020 |
| 2 | 0.611 | 0.127 | 0.240 | 0.039 |
| 3 | 0.523 | 0.012 | 0.245 | 0.014 |

(Position error at the end of the freeze. The goal tolerance is 0.25 m.)

- **The test passes:** in 3 of 3 runs the EKF stayed within the 0.25 m goal tolerance (0.01 to 0.13 m) through the
  freeze, while the stale AMCL pose was 0.52 to 0.61 m off in 3 of 3. The stale AMCL error equals the distance moved.
- Wheel odometry alone was also 0.24 to 0.26 m off, at or just past the tolerance: it had already drifted about 0.18 m
  in the 1.5 m before the freeze. The EKF is better because AMCL kept it corrected until the freeze.
- **After AMCL resumed the EKF was not better than AMCL**: mean error 0.094 against 0.077 m, 95th percentile 0.243
  m, worst 0.485 m. AMCL itself was off by up to 0.585 m for a moment after it resumed, and the EKF, which believes
  AMCL to 0.15 m, followed it. The filter has no outlier rejection yet.

## Two defects the benchmark found

1. **The filter ran away at rest.** The first version fused only forward speed and yaw rate from the odometry.
   Sideways speed was measured by nothing, so its estimate random-walked and the position ran off at about 0.8 m/s
   whenever the robot stood still and AMCL was silent (AMCL publishes only when the robot moves). While the robot
   moved, AMCL corrected it every 5 cm, which hid the fault in normal driving. It showed as a 0.5 to 0.6 m gap at the
   start of two freeze runs. Fix: `vy` (zero for this base) is fused too; a test now requires every velocity state to
   be measured by some source, and the EKF was watched for a minute at rest afterwards (it stayed on AMCL to 1e-13).
2. **My first scoring aligned the EKF to AMCL at the first sample.** The EKF's first sample of a run was stale, so
   that became a constant 0.65 m "error" and made the EKF look much worse than it was. The EKF is in the map frame
   like AMCL and is now compared as it is; only wheel odometry and the ground truth are aligned. A test covers it.

## Limits

- The errors are **drift relative to the start pose**: the estimates and the truth are aligned to AMCL at the first
  sample, so a constant error AMCL has at the start is not measured.
- The IMU is simulated, with noise chosen rather than measured, so a real part with bias and temperature drift would
  do worse. The wheel odometry comes from the simulator's kinematics and drifts only through wheel slip in the
  physics.
- AMCL is frozen with SIGSTOP for 3.5 s, below the Nav2 lifecycle manager's 4 s bond timeout. A longer stall would
  make the manager restart the stack. The 3.5 s freeze is about 0.7 m at 0.2 m/s: it says how the filter bridges a
  short loss, not a long one.
- The filter's noise settings are first values, and one map and one set of routes were used.
- **Nav2 cannot drive while AMCL is silent.** Its transform tolerances (0.2 to 1 s) make the controller abort the
  goal as soon as AMCL stops publishing, so the freeze test cancels the goal and replays the robot's own velocity
  open-loop for 3.5 s. It tests the pose estimate, not navigation through a stall. In normal use the stall rule of
  docs/localization_health.md stops the robot.
- The after-resume behaviour (the EKF follows an AMCL jump) is open: an outlier gate on the AMCL input
  (`pose0_rejection_threshold`) is the likely fix and is not tried.
- Three freeze runs and one normal drive: these are small samples.
- **One unexplained observation.** After the first simulation-and-application restart of the final benchmark, the
  gateway's localization monitor latched a fault reading "AMCL has not updated for 3104.1 s while the robot moved
  3.42 m". A 3.5 s freeze cannot give that number. It was not reproduced in three later attempts (an application-only
  restart followed by a 7 m drive, a plain freeze, and a full fusion-style freeze all gave normal fault texts of 2.3
  to 2.6 s). The cause is not known; if it returns after a restart, check the monitor's time base first.
- Nav2 still drives on AMCL. Using the fused pose for the health monitor or for navigation is a separate step.
