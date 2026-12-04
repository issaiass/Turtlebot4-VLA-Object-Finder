Scenarios: `scenarios.yaml` (version 2, sha256 `b4ba14e15526`)
Started: 2026-12-04T18:13:09+00:00 UTC · trials per scenario: 3 

| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |
|---|---|---|---|---|---|---|
| blue-barrel-near | 3 | 1.0 | 63 s | 5 | 0.35, 0.27, 0.18 | 0.34 s |
| woman-sitting-on-chair | 3 | 1.0 | 648 s | 21 | 0.14, 0.28, 0.28 | 0.321 s |
| orange-cone-mid | 3 | 1.0 | 407 s | 15 | 0.20, 0.40, 0.36 | 0.32 s |
| yellow-box-far | 3 | 1.0 | 768 s | 21 | 0.28, 0.22, 0.28 | 0.319 s |
| green-crate-remote | 3 | 1.0 | 61 s | 7 | 0.47, 0.39, 0.39 | 0.303 s |
| red-chair-second-layout | 3 | 1.0 | 106 s | 5 | 0.22, 0.10, 0.00 | 0.331 s |

Overall: 18 of 18 trials succeeded (rate 1.0).

Notes: One session, depth obstacle layer on. Robot software: the src tree of commit 656f458 (run before the commit, on 3a18aea plus the same source changes). All 18 trials passed; the simulation was never reset. The earlier 16 of 18 (commit d44a2f6) differs in more than the depth layer, so the difference is not attributable to it. Distance to obstacles was not measured. The back-out never ran, so its wheel-slip check was not exercised.
