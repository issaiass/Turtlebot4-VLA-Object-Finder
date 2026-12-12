Spec: `benchmark/navigation_sweep.yaml` (version 1, sha256 `c9aaa04f0b8e`)
Started: 2026-12-12T11:16:39 UTC - drives per configuration: 8

| Configuration | Speed (m/s) | Inflation (m) | Goal tol. (m) | Succeeded | Median time (s) | Median speed (m/s) | End error (m) | Closest (m) | Monitor active (s) | Recoveries |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.2 | 0.5 | 0.25 | 8 of 8 | 41.35 | 0.15 | 0.21 | 0.37 | 0.0 | 0 |
| speed_mps=0.1 | 0.1 | 0.5 | 0.25 | 7 of 8 | 65.6 | 0.09 | 0.25 | 0.38 | 0.0 | 0 |
| speed_mps=0.15 | 0.15 | 0.5 | 0.25 | 8 of 8 | 53.2 | 0.12 | 0.23 | 0.39 | 0.0 | 0 |
| speed_mps=0.25 | 0.25 | 0.5 | 0.25 | 7 of 8 | 37.3 | 0.18 | 0.22 | 0.39 | 0.0 | 9 |
| inflation_m=0.3 | 0.2 | 0.3 | 0.25 | 3 of 7 | 42.3 | 0.17 | 0.25 | 0.36 | 0.0 | 63 |
| inflation_m=0.7 | 0.2 | 0.7 | 0.25 | 7 of 8 | 42.7 | 0.14 | 0.2 | 0.45 | 0.0 | 0 |
| goal_tolerance_m=0.1 | 0.2 | 0.5 | 0.1 | 7 of 8 | 49.1 | 0.15 | 0.06 | 0.35 | 0.0 | 30 |
| goal_tolerance_m=0.4 | 0.2 | 0.5 | 0.4 | 8 of 8 | 39.5 | 0.16 | 0.39 | 0.44 | 0.0 | 0 |
