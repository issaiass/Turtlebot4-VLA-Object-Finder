# Nav2 steering by the EKF pose (plan tasks 37-F.1 and 37-F.2)

Until now Nav2 steered by AMCL and the EKF of [ekf_fusion.md](ekf_fusion.md) was a second estimate beside it. This lets
Nav2 steer by the EKF instead, behind a switch that is **off by default**, and compares the two on the same drives in the
simulator. Added 2026-12-18.

## The switch (37-F.1)

Nav2 does not read a pose topic. It asks TF where `base_link` is in `map`; that is `map -> odom` (one publisher) chained
with `odom -> base_link` (the base). So "Nav2 steers by the EKF" means the EKF publishes `map -> odom` and AMCL does
not. Two publishers would make the transform jump between two estimates, so one argument changes both:

| `nav_pose` | `map -> odom` from | AMCL's transform | EKF `publish_tf` | Used |
|---|---|---|---|---|
| `amcl` (default) | AMCL | on | off | as before 37-F |
| `ekf` | the EKF | off | on, dated 0.1 s ahead, started at AMCL's initial pose | Nav2 steers by the EKF |

- Launch: `navigation.launch.py nav_pose:=ekf`. With compose: `NAV_POSE=ekf docker compose ... up -d application`.
- The decision is in `vlm_nav/pose_source.py` (`localization_settings`), so tests can read it without ROS
  (`test_pose_source.py`: exactly one publisher for each choice, the default equals the old files, the filter starts at
  AMCL's start pose, the transform is dated ahead).
- AMCL keeps running in `ekf` mode: its pose is still the EKF's absolute input, and the tag localizer and the
  start-position check still use it. Only its transform is off.
- Checked at start in the simulator (`startup_*.jsonl`): `ros2 param get` shows `tf_broadcast False` and
  `publish_tf True`; `map -> odom` arrives at 18.4 per second (AMCL alone: 4.7); the TF pose is 1.2 cm from the truth, as
  AMCL's is.

## What it needed

The first run with the EKF aborted 3 of 18 drives with `Lookup would require extrapolation into the future. Requested
time 378.012000 but the latest data is at time 377.961000`. The EKF stamps `map -> odom` with the filter's own time, always
a little in the past, and Nav2 asks TF for the latest. The pose was fine (the EKF stayed within 0.17 m of the truth in
all three), the transform was late. `transform_time_offset: 0.1` dates it ahead, as AMCL's `transform_tolerance` does. The
first run is kept: `benchmark/ekf-in-nav2-2026-12-18/routes_ekf_first.jsonl`.

## Method (37-F.2)

`scripts/dev/ekf_nav_probe.py` through `scripts/dev/kidnapped_robot.sh` (a throwaway container, simulator and navigation
stack, no network), once with the default and once with `NAV_ARGS="nav_pose:=ekf"`. Every drive is the real agent robot
(`RobotExecutor`) asking Nav2 from the dock to one of the six goals `HEALTHY_GOALS`. At 10 Hz the probe compares three
estimates with the true pose of the Gazebo model: the TF pose (what Nav2 steers by), AMCL and the EKF. Scoring:
`vlm_nav/nav_pose_report.py` (pools samples), `scripts/dev/nav_pose_report.py`.

```bash
NAV_OVERLAY=src REPEATS=3 PROBE=ekf_nav_probe.py KIDNAP_CODE=src/vlm_nav \
  bash scripts/dev/kidnapped_robot.sh OUT_amcl.jsonl routes
NAV_OVERLAY=src NAV_ARGS="nav_pose:=ekf" REPEATS=3 PROBE=ekf_nav_probe.py KIDNAP_CODE=src/vlm_nav \
  bash scripts/dev/kidnapped_robot.sh OUT_ekf.jsonl routes          # sets: startup routes freeze
python3 scripts/dev/nav_pose_report.py OUT_amcl.jsonl OUT_ekf.jsonl [--kind freeze]
```

## Results (simulation, 2026-12-18)

Raw lines and the full tables: `benchmark/ekf-in-nav2-2026-12-18/`.

### Healthy drives, 6 goals three times each (18 drives per mode)

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Drives that reported arrival | 18 of 18 | 18 of 18 |
| Robot within 0.25 m of the goal | 14 of 18 | 12 of 18 |
| Goal error, mean / worst (m) | 0.222 / 0.324 | 0.234 / 0.313 |
| Drive time, mean (s) | 31.0 | 31.1 |
| Pose error of what Nav2 steers by: mean / 95th pct / max (m) | 0.049 / 0.087 / 0.313 | 0.047 / 0.094 / 0.399 |

**No difference that these drives can show.** The EKF follows AMCL while AMCL is healthy, so it cannot beat it by much;
12 against 14 within tolerance is two drives of 18, and the goal errors are the same. The largest pose error is bigger
with the EKF: three of its drives went past 0.3 m (0.40, 0.39 and 0.32 m) and only one of AMCL's did (0.31 m). The
cause was not looked into.

### AMCL stopped for 3.5 s after 1.5 m of the drive (6 goals twice, 12 drives per mode)

AMCL is frozen with SIGSTOP, as in the fusion benchmark (below the 4 s bond timeout of Nav2's lifecycle manager).

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Robot within 0.25 m of the goal | **0 of 12** | **10 of 12** |
| Goal error, mean / worst (m) | 1.814 / 4.773 | 0.209 / 0.328 |
| Drive time, mean (s) | 13.3 | 28.7 |
| Drives that reported arrival | 0 of 12 | 0 of 12 |

- **With AMCL, Nav2 gives up about a second after the freeze.** AMCL's transform expires (its tolerance is 1 s), Nav2
  loses the robot and ends the drive after 1.8 m of driving (10 to 17 s), 0.37 to 4.77 m short of the goal.
- **With the EKF, Nav2 keeps driving through the freeze** and ends at the goal in 10 of 12 drives; the other two stopped
  0.33 and 0.25 m away, at the edge of the tolerance. The filter keeps `map -> odom` going from the wheels and the IMU.
- **Neither reports an arrival, and that is the localization monitor, not Nav2.** In all 12 drives with the EKF the agent
  was told "AMCL has not updated for 2.0 to 2.2 s while the robot moved 0.34 to 0.40 m" (`localization.py`) and refused to
  call it an arrival. That rule was written for the case where AMCL is the only estimate. With the EKF steering, a fresh
  EKF could count as enough, but that is a safety rule, so it was **not changed**: it is the owner's decision.
- The pose Nav2 steers by is worse with the EKF in this table (mean 0.068, max 0.64 m, against 0.031 and 0.16 m). The
  AMCL drives are 13 s long and end at the freeze, the EKF drives are 29 s and include the stall and the correction when
  AMCL resumes, so the two are not the same exposure. Read it as: the EKF drifts up to 0.6 m after a 3.5 s stall and is
  pulled back by AMCL when it resumes.

## Decision

**Kept as a switch, off by default.** On healthy drives the EKF gives no gain, and the default does not change. The one
case it helps is an AMCL stall, where Nav2 on AMCL abandons every drive and Nav2 on the EKF finishes 10 of 12. Whether to
turn it on depends on that stall being a fault worth riding through, and on a change to the monitor that is not made here.

## Limits

- Simulation only; one world; a stall made by stopping the process, not a real overload; 12 to 18 drives per mode.
- The goals are the six of `HEALTHY_GOALS` from the dock. The kidnapped-robot sets (`docs/kidnapped_robot.md`) were not
  run with the EKF: after a kidnap the filter has no outlier rejection (docs/ekf_fusion.md) and follows AMCL.
- Not tried: a longer stall (over 4 s the lifecycle manager shuts Nav2 down), real hardware, and the AprilTag
  correction while driving (37-F.3).
- The mean pose error of what Nav2 steers by is measured against the Gazebo pose, which is exact; on a robot there is no
  such reference.
