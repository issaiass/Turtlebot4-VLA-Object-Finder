Scenarios: `scenarios.yaml` (version 1, sha256 `1cb9d7aa7822`)
Started: 2026-12-02T20:32:01+00:00 UTC · trials per scenario: 3 

| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |
|---|---|---|---|---|---|---|
| blue-barrel-near | 3 | 1.0 | 61 s | 5 | 0.32, 0.32, 0.34 | 0.308 s |
| cardboard-box-centre | 3 | 0.333 | 106 s | 5 | 0.10 | 0.303 s |
| orange-cone-mid | 3 | 1.0 | 166 s | 7 | 0.36, 0.32, 0.10 | 0.303 s |
| yellow-box-far | 3 | 1.0 | 693 s | 19 | 0.30, 0.32, 0.22 | 0.322 s |
| green-crate-remote | 3 | 1.0 | 61 s | 7 | 0.46, 0.27, 0.47 | 0.333 s |
| red-chair-second-layout | 3 | 1.0 | 386 s | 7 | 0.22, 0.45, 0.32 | 0.329 s |

Overall: 16 of 18 trials succeeded (rate 0.889).

Notes: two sessions of the same build with a simulation and application restart between them. The first three scenarios come from `full-live-4/`, the last three from `full-live-4-rest/`. The first session's wedged yellow-box attempt and its not-started trials are replaced. Position errors and medians list passed trials; the two failed cardboard-box-centre trials stored positions 5.70 m from the truth.
