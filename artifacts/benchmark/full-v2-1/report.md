Scenarios: `scenarios.yaml` (version 2, sha256 `b4ba14e15526`)
Started: 2026-12-03T10:33:56+00:00 UTC · trials per scenario: 3 

| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |
|---|---|---|---|---|---|---|
| blue-barrel-near | 3 | 1.0 | 76 s | 5 | 0.27, 0.47, 0.34 | 0.267 s |
| woman-sitting-on-chair | 3 | 1.0 | 1341 s | 37 | 0.40, 0.32, 0.32 | 0.309 s |
| orange-cone-mid | 3 | 1.0 | 443 s | 15 | 0.36, 0.36, 0.28 | 0.317 s |
| yellow-box-far | 3 | 1.0 | 633 s | 21 | 0.32, 0.36, 0.22 | 0.314 s |
| green-crate-remote | 3 | 0.667 | 38.5 s | 7.0 | 0.40, 0.40 | 0.287 s |
| red-chair-second-layout | 3 | 1.0 | 407 s | 9 | 0.32, 0.45, 0.32 | 0.333 s |

Overall: 17 of 18 trials succeeded (rate 0.944).

Notes: position errors and medians list passed trials; the failed green-crate-remote trial stored a position 0.56 m from the truth. No back-out was triggered.
