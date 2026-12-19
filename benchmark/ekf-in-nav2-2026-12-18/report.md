# Nav2 on AMCL and on the EKF (plan 37-F.2), simulation, 2026-12-18

## Healthy drives (6 goals x 3, from the dock)

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Drives run (invalid) | 18 (0) | 18 (0) |
| Drives that reported arrival | 18 of 18 | 18 of 18 |
| Robot within 0.25 m of the goal | 14 of 18 | 12 of 18 |
| Goal error, true, mean (m) | 0.222 | 0.234 |
| Goal error, true, worst (m) | 0.324 | 0.313 |
| Drive time, mean (s) | 31.0 | 31.1 |
| Seconds until Nav2's pose is right after the start is set, mean | 0.0 | 0.0 |
| Position error of what Nav2 steers by, mean (m) | 0.049 | 0.047 |
| Position error of what Nav2 steers by, p95 (m) | 0.087 | 0.094 |
| Position error of what Nav2 steers by, max (m) | 0.313 | 0.399 |
| Position error of AMCL, mean (m) | 0.066 | 0.058 |
| Position error of AMCL, p95 (m) | 0.114 | 0.106 |
| Position error of AMCL, max (m) | 0.219 | 0.249 |
| Position error of EKF, mean (m) | 0.051 | 0.045 |
| Position error of EKF, p95 (m) | 0.089 | 0.079 |
| Position error of EKF, max (m) | 0.191 | 0.170 |

## AMCL stopped for 3.5 s after 1.5 m of the drive (6 goals x 2)

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Drives run (invalid) | 12 (0) | 12 (0) |
| Drives that reported arrival | 0 of 12 | 0 of 12 |
| Robot within 0.25 m of the goal | 0 of 12 | 10 of 12 |
| Goal error, true, mean (m) | 1.814 | 0.209 |
| Goal error, true, worst (m) | 4.773 | 0.328 |
| Drive time, mean (s) | 13.3 | 28.7 |
| Seconds until Nav2's pose is right after the start is set, mean | 0.0 | 0.0 |
| Position error of what Nav2 steers by, mean (m) | 0.031 | 0.068 |
| Position error of what Nav2 steers by, p95 (m) | 0.065 | 0.172 |
| Position error of what Nav2 steers by, max (m) | 0.163 | 0.637 |
| Position error of AMCL, mean (m) | 0.071 | 0.106 |
| Position error of AMCL, p95 (m) | 0.221 | 0.418 |
| Position error of AMCL, max (m) | 0.372 | 0.739 |
| Position error of EKF, mean (m) | 0.035 | 0.062 |
| Position error of EKF, p95 (m) | 0.073 | 0.139 |
| Position error of EKF, max (m) | 0.096 | 0.602 |

Drives that did not report arrival with Nav2 on AMCL: [[-3.0, 1.5], [0.0, 1.5], [-4.5, 0.5], [-6.0, -4.0], [3.0, 1.5], [-2.0, -3.0], [-3.0, 1.5], [0.0, 1.5], [-4.5, 0.5], [-6.0, -4.0], [3.0, 1.5], [-2.0, -3.0]]

Drives that did not report arrival with Nav2 on EKF: [[-3.0, 1.5], [0.0, 1.5], [-4.5, 0.5], [-6.0, -4.0], [3.0, 1.5], [-2.0, -3.0], [-3.0, 1.5], [0.0, 1.5], [-4.5, 0.5], [-6.0, -4.0], [3.0, 1.5], [-2.0, -3.0]]

## First run with the EKF, before the transform was dated ahead (healthy drives)

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Drives run (invalid) | 18 (0) | 18 (0) |
| Drives that reported arrival | 18 of 18 | 15 of 18 |
| Robot within 0.25 m of the goal | 14 of 18 | 12 of 18 |
| Goal error, true, mean (m) | 0.222 | 0.337 |
| Goal error, true, worst (m) | 0.324 | 1.689 |
| Drive time, mean (s) | 31.0 | 28.8 |
| Seconds until Nav2's pose is right after the start is set, mean | 0.0 | 0.0 |
| Position error of what Nav2 steers by, mean (m) | 0.049 | 0.056 |
| Position error of what Nav2 steers by, p95 (m) | 0.087 | 0.120 |
| Position error of what Nav2 steers by, max (m) | 0.313 | 0.528 |
| Position error of AMCL, mean (m) | 0.066 | 0.066 |
| Position error of AMCL, p95 (m) | 0.114 | 0.119 |
| Position error of AMCL, max (m) | 0.219 | 0.222 |
| Position error of EKF, mean (m) | 0.051 | 0.051 |
| Position error of EKF, p95 (m) | 0.089 | 0.092 |
| Position error of EKF, max (m) | 0.191 | 0.190 |

Drives that did not report arrival with Nav2 on EKF: [[-6.0, -4.0], [0.0, 1.5], [-3.0, 1.5]]
