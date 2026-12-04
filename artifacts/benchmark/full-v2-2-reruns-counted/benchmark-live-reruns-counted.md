Scenarios: `scenarios.yaml` (version 2, sha256 `b4ba14e15526`)
Started: 2026-12-03T23:39:14+00:00 UTC · trials per scenario: 3 

| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |
|---|---|---|---|---|---|---|
| blue-barrel-near | 3 | 1.0 | 91 s | 5 | 0.32, 0.34, 0.35 | 0.276 s |
| woman-sitting-on-chair | 3 | 0.667 | 1423.5 s | 38.0 | 0.32, 0.40 | 0.291 s |
| orange-cone-mid | 3 | 1.0 | 154 s | 7 | 0.36, 0.30, 0.14 | 0.268 s |
| yellow-box-far | 3 | 1.0 | 543 s | 17 | 0.32, 0.32, 0.32 | 0.305 s |
| green-crate-remote | 3 | 1.0 | 61 s | 7 | 0.46, 0.39, 0.40 | 0.324 s |
| red-chair-second-layout | 3 | 1.0 | 392 s | 10 | 0.22, 0.20, 0.40 | 0.311 s |

Overall: 17 of 18 trials succeeded (rate 0.944).

Original run, every trial counted once: 16 of 18.

Notes: Not a single-build score. This is the 16 of 18 run (full-v2-2-final, commit d44a2f6) with its two failed trials replaced by one rerun each, on 2026-12-04, on d44a2f6 plus the uncommitted jam fixes (wheel-slip check, search from a tight spot, closer-look clearance). Only failed trials were rerun. woman-sitting-on-chair failed again (40-step limit, person not confirmed); orange-cone-mid passed. No jam occurred, so the jam fixes were not exercised. Position errors and medians list passed trials.
