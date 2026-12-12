Run: 2026-12-12T15:42:14 UTC, 2765 samples at 10 Hz.

### Normal driving (dock, aisle A, crossing, dock)

| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | Max heading (rad) |
|---|---|---|---|---|---|---|
| amcl | 0.066 | 0.135 | 0.201 | 0.042 | 0.023 | 0.114 |
| ekf | 0.06 | 0.13 | 0.163 | 0.033 | 0.015 | 0.07 |
| odom | 1.102 | 1.596 | 1.63 | 1.022 | 0.114 | 0.378 |

### Freeze runs, before the freeze

| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | Max heading (rad) |
|---|---|---|---|---|---|---|
| amcl | 0.052 | 0.112 | 0.132 | 0.053 | 0.032 | 0.137 |
| ekf | 0.034 | 0.086 | 0.105 | 0.024 | 0.023 | 0.06 |
| odom | 0.058 | 0.167 | 0.189 | 0.179 | 0.092 | 0.132 |

### Freeze runs, AMCL frozen 3.5 s

| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | Max heading (rad) |
|---|---|---|---|---|---|---|
| amcl | 0.271 | 0.548 | 0.611 | 0.523 | 0.044 | 0.191 |
| ekf | 0.058 | 0.122 | 0.127 | 0.012 | 0.024 | 0.042 |
| odom | 0.21 | 0.247 | 0.259 | 0.245 | 0.126 | 0.132 |

### Freeze runs, after AMCL resumed

| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | Max heading (rad) |
|---|---|---|---|---|---|---|
| amcl | 0.077 | 0.134 | 0.585 | 0.049 | 0.034 | 0.183 |
| ekf | 0.094 | 0.243 | 0.485 | 0.052 | 0.022 | 0.145 |
| odom | 0.207 | 0.305 | 0.316 | 0.305 | 0.256 | 0.376 |

### End of each freeze

| Run | AMCL, stale (m) | EKF (m) | Wheel odometry (m) | EKF heading (rad) | Odometry heading (rad) |
|---|---|---|---|---|---|
| 1 | 0.581 | 0.038 | 0.259 | 0.02 | 0.129 |
| 2 | 0.611 | 0.127 | 0.24 | 0.039 | 0.124 |
| 3 | 0.523 | 0.012 | 0.245 | 0.014 | 0.131 |
