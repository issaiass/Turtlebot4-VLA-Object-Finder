Each cell: mean over the runs (lowest to highest). ATE with `fit` alignment, RPE over 1 m.

### Route `loop`: 3 runs, 24.4 to 24.8 m

| Estimate | ATE RMSE (m) | ATE max (m) | ATE heading RMSE (rad) | RPE RMSE (m) | RPE heading RMSE (rad) |
|---|---|---|---|---|---|
| slam | 0.017 (0.014 to 0.022) | 0.073 (0.066 to 0.082) | 0.053 (0.052 to 0.054) | 0.045 (0.040 to 0.050) | 0.049 (0.047 to 0.051) |
| amcl | 0.069 (0.068 to 0.069) | 0.181 (0.169 to 0.204) | 0.020 (0.018 to 0.022) | 0.067 (0.061 to 0.073) | 0.023 (0.021 to 0.025) |
| odom | 0.482 (0.475 to 0.490) | 1.155 (1.136 to 1.169) | 0.134 (0.132 to 0.137) | 0.044 (0.043 to 0.045) | 0.073 (0.072 to 0.074) |

### Route `double-loop`: 3 runs, 49.3 to 49.9 m

| Estimate | ATE RMSE (m) | ATE max (m) | ATE heading RMSE (rad) | RPE RMSE (m) | RPE heading RMSE (rad) |
|---|---|---|---|---|---|
| slam | 0.016 (0.014 to 0.020) | 0.064 (0.059 to 0.067) | 0.060 (0.051 to 0.076) | 0.039 (0.037 to 0.041) | 0.048 (0.043 to 0.057) |
| amcl | 0.074 (0.058 to 0.086) | 0.261 (0.204 to 0.332) | 0.021 (0.020 to 0.022) | 0.071 (0.058 to 0.078) | 0.025 (0.025 to 0.026) |
| odom | 0.935 (0.914 to 0.954) | 1.677 (1.623 to 1.720) | 0.241 (0.239 to 0.242) | 0.042 (0.038 to 0.044) | 0.071 (0.069 to 0.073) |

### SLAM map against the reference map

Wall cells of each SLAM map against the nearest wall of the reference. Matched: within 0.5 m; median and 95th percentile are over the matched cells.

| Run | Wall cells | Matched | Within 0.1 m | Median (m) | 95th pct (m) |
|---|---|---|---|---|---|
| loop-1 | 1745 | 88% | 85% | 0.018 | 0.067 |
| loop-2 | 1728 | 89% | 87% | 0.017 | 0.071 |
| loop-3 | 1679 | 88% | 86% | 0.017 | 0.072 |
| double-1 | 2194 | 90% | 88% | 0.017 | 0.076 |
| double-2 | 2231 | 90% | 88% | 0.018 | 0.076 |
| double-3 | 2156 | 90% | 88% | 0.017 | 0.070 |
