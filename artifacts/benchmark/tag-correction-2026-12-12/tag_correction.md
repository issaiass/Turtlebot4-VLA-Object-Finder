Run: 2026-12-12T20:41:52 UTC, 6 drift runs, robot standing still.

| Stop | Drift given to AMCL (m, m, rad) | AMCL error then (m) | Without the localizer, 5 s later (m) | Seconds to under 0.25 m | Final error (m) | Final heading error (rad) |
|---|---|---|---|---|---|---|
| dock, facing tag 0 | (0.5, 0.3, 0.2) | 0.58 | 0.58 | 1.2 | 0.026 | 0.006 |
| dock, facing tag 0 | (-0.4, 0.2, -0.15) | 0.44 | 0.44 | 1.3 | 0.015 | 0.005 |
| dock, facing tag 0 | (0.0, -0.6, 0.3) | 0.59 | 0.59 | 1.3 | 0.031 | 0.002 |
| aisle A stop, facing tag 1 | (0.5, 0.3, 0.2) | 0.58 | 0.58 | 1.2 | 0.100 | 0.054 |
| aisle A stop, facing tag 1 | (-0.4, 0.2, -0.15) | 0.45 | 0.45 | 1.2 | 0.097 | 0.059 |
| aisle A stop, facing tag 1 | (0.0, -0.6, 0.3) | 0.60 | 0.60 | 1.6 | 0.124 | 0.056 |

- Corrected to under the goal tolerance (0.25 m): 6 of 6.
- Without the localizer the drift stayed over the tolerance: 6 of 6.
- Time to under the tolerance: median 1.24 s, longest 1.62 s.
- Final error: at most 0.124 m and 0.059 rad.
