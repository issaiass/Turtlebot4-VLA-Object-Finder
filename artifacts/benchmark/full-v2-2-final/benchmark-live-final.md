Scenarios: `scenarios.yaml` (version 2, sha256 `b4ba14e15526`)
Started: 2026-12-03T23:39:14+00:00 UTC · trials per scenario: 3 

| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |
|---|---|---|---|---|---|---|
| blue-barrel-near | 3 | 1.0 | 91 s | 5 | 0.32, 0.34, 0.35 | 0.276 s |
| woman-sitting-on-chair | 3 | 0.667 | 1423.5 s | 38.0 | 0.32, 0.40 | 0.297 s |
| orange-cone-mid | 3 | 0.667 | 124.5 s | 7.0 | 0.30, 0.14 | 0.259 s |
| yellow-box-far | 3 | 1.0 | 543 s | 17 | 0.32, 0.32, 0.32 | 0.305 s |
| green-crate-remote | 3 | 1.0 | 61 s | 7 | 0.46, 0.39, 0.40 | 0.324 s |
| red-chair-second-layout | 3 | 1.0 | 392 s | 10 | 0.22, 0.20, 0.40 | 0.311 s |

Overall: 16 of 18 trials succeeded (rate 0.889).

Notes: Robot software of commit d44a2f6, three sessions. The first session ran blue-barrel-near and two woman-sitting-on-chair trials (the second failed: robot jammed), then the robot stayed stuck and 13 trials never started. After a simulation and application restart, the second and third sessions ran those 13 with the benchmark script changed to clear the stop flag and to reset a stuck simulation (no reset was needed). The robot software was not changed. The two failures: woman-sitting-on-chair trial 2 (jam, the robot stayed stuck afterwards) and orange-cone-mid trial 1 (wedged after moving closer to a likely sighting; no search viewpoint from there). Position errors and medians list passed trials.
