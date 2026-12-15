# Trajectory error: ATE and RPE (plan task 37-A.2)

A script that scores recorded pose estimates against the true pose. It reads files and moves no robot. Added
2026-12-14. SLAM and AMCL were then compared on six drives recorded the same day.

## Run it

```bash
python3 scripts/runtime/trajectory_error.py RUN.json [MORE.json] --out FOLDER
```

The input is `{"rows": [{"t", "truth", "amcl", "slam", ...}]}`, each pose `(x, y, yaw)`, the format
`scripts/dev/fusion_probe.py` writes. Code: `src/vlm_nav/vlm_nav/trajectory_error.py`; 14 tests in
`test_trajectory_error.py`.

## Record a drive (task 37-A.1)

```bash
python3 scripts/runtime/trajectory_record.py                # check only: the robot stays still
python3 scripts/runtime/trajectory_record.py --route loop   # THE ROBOT DRIVES; start at the dock, no mission running
```

A second SLAM instance runs beside AMCL for the run. It publishes no transform and has its own map frame and topic, so
Nav2 is not affected. AMCL and SLAM poses are published only now and then, so each is applied to the odometry of the
sample's time (`vlm_nav/pose_record.py`). Routes: `out-and-back`, `loop`, `double-loop`; `--no-loop-closing` turns loop
closing off. Recordings go to `artifacts/localization/` (git-ignored). The check run was done on 2026-12-14: AMCL, SLAM,
odometry, truth and the SLAM map arrived, and the second instance published no transform.

## Method

- **ATE** (absolute trajectory error): one rigid transform (rotation and shift, no scale) is applied to the whole
  estimate, then the error of every pose is taken. `--align fit` (default) takes the least-squares transform, `first`
  puts the first estimate on the first true pose (drift since the start), `none` applies nothing.
- **RPE** (relative pose error): the error of the motion between two samples, seen from the first. The second sample is
  at least 1 m further along the true path (`--delta-m`), or a set time later (`--delta-s`). It needs no alignment.
- All estimates of one file are scored on the same samples.

## SLAM and AMCL on six drives (simulation, 2026-12-14)

Three runs of `loop` (about 25 m) and three of `double-loop` (about 50 m), all legs succeeded. Mean over the three runs,
lowest to highest in brackets. Full report: `artifacts/benchmark/slam-amcl-2026-12-14/slam_amcl.md`.

| Route | Estimate | ATE RMSE (m) | ATE heading RMSE (rad) | RPE RMSE over 1 m (m) |
|---|---|---|---|---|
| `loop` | SLAM | 0.017 (0.014 to 0.022) | 0.053 (0.052 to 0.054) | 0.045 (0.040 to 0.050) |
| | AMCL | 0.069 (0.068 to 0.069) | 0.020 (0.018 to 0.022) | 0.067 (0.061 to 0.073) |
| | Wheel odometry | 0.482 (0.475 to 0.490) | 0.134 (0.132 to 0.137) | 0.044 (0.043 to 0.045) |
| `double-loop` | SLAM | 0.016 (0.014 to 0.020) | 0.060 (0.051 to 0.076) | 0.039 (0.037 to 0.041) |
| | AMCL | 0.074 (0.058 to 0.086) | 0.021 (0.020 to 0.022) | 0.071 (0.058 to 0.078) |
| | Wheel odometry | 0.935 (0.914 to 0.954) | 0.241 (0.239 to 0.242) | 0.042 (0.038 to 0.044) |

- **Position:** SLAM is closer to the truth than AMCL on every run. Odometry error about doubles with the distance;
  SLAM's and AMCL's do not.
- **Heading:** SLAM is worse than AMCL. In the trial drive its heading was within 0.007 rad while it published. It
  publishes no pose while the robot turns in place (gaps up to 28 s over the runs), and the odometry yaw drifts in
  those turns. AMCL updates during turns.
- **Map:** wall cells of the six SLAM maps lie a median 0.017 to 0.018 m from the walls of the reference map (95th
  percentile 0.067 to 0.076 m), 85 to 88% within 0.1 m. 10 to 12% have no reference wall within 0.5 m; why was not
  looked at. Method: `vlm_nav/map_error.py` (placed with the recorded poses, refined by point-to-line matching).
- **Loop closure (2026-12-15):** three more `double-loop` drives ran two SLAM instances side by side on the same
  drive, one with loop closing and one without (`--compare-loop-closing`; files in
  `artifacts/benchmark/loop-closing-2026-12-15/`). ATE RMSE with loop closing 0.016, 0.017, 0.019 m (mean 0.017); without
  0.030, 0.021, 0.022 m (mean 0.024). The heading error (0.056 rad) and RPE did not change. The gain is about 7 mm,
  which is small for three runs; only the first run differs clearly. Map error (walls against the reference map,
  median / 95th percentile): with loop closing 0.018 / 0.079, 0.017 / 0.074, 0.016 / 0.070 m; without 0.025 / 0.099,
  0.017 / 0.071, 0.018 / 0.074 m. In run 1 the map without loop closing has 2803 wall cells against 2215, which is what
  doubled walls look like. Whether a loop actually closed was not logged (the SLAM log holds no loop-closure lines), so
  this is an indication, not proof. Combined report: `artifacts/benchmark/loop-closing-2026-12-15/slam_amcl.md`
  (made by `scripts/runtime/localization_report.py`, which now handles runs with both instances).

Limits of this comparison: simulation, one warehouse, one set of goals. AMCL localizes on the prebuilt reference map, so
that map's own error is part of AMCL's; SLAM is aligned to the truth with its own best fit. The reference map is the one
shipped with the simulation, not a measured ground truth.

## The EKF recordings (simulation, 2026-12-12)

ATE with `fit`, RPE over 1 m. Full table: `artifacts/benchmark/trajectory-error-2026-12-14/trajectory_error.md`.

| Recording | Estimate | ATE RMSE (m) | ATE max (m) | RPE RMSE (m) | RPE max (m) |
|---|---|---|---|---|---|
| Normal drive, 24.2 m | AMCL | 0.072 | 0.187 | 0.071 | 0.162 |
| | EKF | 0.066 | 0.177 | 0.063 | 0.169 |
| | Wheel odometry | 0.434 | 1.165 | 0.043 | 0.218 |
| Three runs with AMCL frozen 3.5 s, 3.8 to 3.9 m each | AMCL | 0.114 to 0.142 | 0.469 to 0.555 | 0.192 to 0.265 | 0.503 to 0.647 |
| | EKF | 0.035 to 0.094 | 0.076 to 0.455 | 0.030 to 0.057 | 0.063 to 0.092 |
| | Wheel odometry | 0.097 to 0.102 | 0.211 to 0.213 | 0.069 to 0.072 | 0.168 to 0.174 |

- On the normal drive the EKF and AMCL are about the same. Wheel odometry is good over 1 m and drifts over the drive.
- With AMCL frozen, its stale pose shows in both measures. The EKF stays closer, except for a largest ATE of 0.455 m in
  one run.

## Limits

- For the EKF table: one normal drive and three short freeze runs; no confidence intervals.
- `fit` removes a constant offset of an estimate, so such an offset is not measured. Each estimate gets its own
  transform.
- These numbers differ from [ekf_fusion.md](ekf_fusion.md), which aligns at the first sample and reports mean errors.
  Do not mix the two.
- Samples are 10 a second. AMCL updates less often, so its last pose counts until the next one.
- The EKF takes the AMCL pose as an input, so the two are not independent.
- The recordings themselves are not published (`artifacts/fusion_*.json`, git-ignored), so only the report is in the
  repository.
