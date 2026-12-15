Each cell: mean over the runs (lowest to highest). ATE with `fit` alignment, RPE over 1 m.

### Route `double-loop`: 3 runs, 49.3 to 49.9 m

| Estimate | ATE RMSE (m) | ATE max (m) | ATE heading RMSE (rad) | RPE RMSE (m) | RPE heading RMSE (rad) |
|---|---|---|---|---|---|
| slam | 0.017 (0.016 to 0.019) | 0.071 (0.062 to 0.079) | 0.056 (0.056 to 0.056) | 0.041 (0.040 to 0.042) | 0.048 (0.047 to 0.048) |
| slam_noloop | 0.024 (0.021 to 0.030) | 0.081 (0.080 to 0.082) | 0.056 (0.055 to 0.056) | 0.041 (0.040 to 0.043) | 0.047 (0.047 to 0.048) |
| amcl | 0.091 (0.081 to 0.111) | 0.242 (0.197 to 0.296) | 0.021 (0.020 to 0.022) | 0.075 (0.067 to 0.080) | 0.024 (0.022 to 0.027) |
| odom | 0.917 (0.898 to 0.928) | 1.685 (1.619 to 1.729) | 0.239 (0.235 to 0.242) | 0.043 (0.043 to 0.044) | 0.072 (0.071 to 0.072) |

### SLAM map against the reference map

Wall cells of each SLAM map against the nearest wall of the reference. Matched: within 0.5 m; median and 95th percentile are over the matched cells.

| Run | Wall cells | Matched | Within 0.1 m | Median (m) | 95th pct (m) |
|---|---|---|---|---|---|
| double-lc-1 | 2215 | 90% | 88% | 0.018 | 0.079 |
| double-lc-1 no loop closing | 2803 | 90% | 86% | 0.025 | 0.099 |
| double-lc-2 | 2223 | 90% | 88% | 0.017 | 0.074 |
| double-lc-2 no loop closing | 2279 | 90% | 87% | 0.017 | 0.071 |
| double-lc-3 | 2179 | 90% | 88% | 0.016 | 0.070 |
| double-lc-3 no loop closing | 2440 | 90% | 88% | 0.018 | 0.074 |
