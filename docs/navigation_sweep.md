# Navigation parameter sweep (plan task 30-P.1)

Does the baseline in `nav2.yaml` hold up if one of three settings changes? Measured on the live simulation on
2026-12-12 with `scripts/runtime/nav_sweep.py` (spec: `benchmark/navigation_sweep.yaml`, version 1).
Report: `artifacts/benchmark/nav-sweep-2026-12-12/nav_sweep.md` and `nav_sweep.json` (every drive, with its numbers).

## What was measured

- One setting changes at a time; the others stay at the baseline (speed 0.20 m/s, inflation 0.5 m, goal tolerance 0.25 m).
  Speed: 0.10, 0.15, 0.20, 0.25 m/s (0.25 is the envelope limit). Inflation: 0.3, 0.5, 0.7 m. Goal tolerance: 0.10, 0.25, 0.40 m.
- Two routes from the dock, each driven out and back, twice: **open floor** (to (1, 0), 4.7 m, past the central
  crossing) and **aisle A** (to (-6, -8), 7.3 m). 8 drives per configuration, 8 configurations: 64 planned.
  63 were attempted; 1 was skipped (below).
- Plain Nav2 `NavigateToPose` with the default tree, no mission, no VLM. Parameters are set live through the Nav2
  parameter services and read back; the baseline is restored at the end (checked afterwards: 0.2, 0.5, 0.25).
- Fair start: a drive begins within 0.6 m of its start point. If not, the robot is driven there with the baseline
  settings first and that drive is not measured.
- Per drive: Nav2 status (4 = succeeded), time, path length, mean and peak speed, error to the goal (AMCL pose at the
  end), nearest lidar return, seconds the collision monitor was active, and recoveries.

## Results

Times and speeds are medians of the drives that succeeded. "Succeeded" counts all attempted drives.

| Configuration | Succeeded | Median time (s) | Median speed (m/s) | End error (m) | Closest (m) | Recoveries |
|---|---|---|---|---|---|---|
| baseline (0.20 / 0.5 / 0.25) | 8 of 8 | 41.4 | 0.15 | 0.21 | 0.37 | 0 |
| speed 0.10 | 7 of 8 | 65.6 | 0.09 | 0.25 | 0.38 | 0 |
| speed 0.15 | 8 of 8 | 53.2 | 0.12 | 0.23 | 0.39 | 0 |
| speed 0.25 | 7 of 8 | 37.3 | 0.18 | 0.22 | 0.39 | 9 |
| inflation 0.3 | 3 of 7 | 42.3 | 0.17 | 0.25 | 0.36 | 63 |
| inflation 0.7 | 7 of 8 | 42.7 | 0.14 | 0.20 | 0.45 | 0 |
| goal tolerance 0.10 | 7 of 8 | 49.1 | 0.15 | 0.06 | 0.35 | 30 |
| goal tolerance 0.40 | 8 of 8 | 39.5 | 0.16 | 0.39 | 0.44 | 0 |

The collision monitor never acted in any drive (0.0 s everywhere).

## What the numbers say

- **Inflation 0.3 m is the one clear problem.** All 4 open-floor drives failed (63 recoveries, 15 to 17 each), and
  the robot made little progress (0.9 to 4.2 m of path against 4.7 m needed). The 3 aisle drives succeeded. The
  closest lidar return (0.36 m) is no better than at the baseline, so the smaller margin buys nothing and costs
  reliability. Keep the inflation at 0.5 m or more.
- **Inflation 0.7 m** was as fast as the baseline and kept 0.45 m from obstacles instead of 0.37 m. It has one failed
  drive (see below). It is a candidate if more margin is wanted; this sweep does not show that it is needed.
- **Speed** behaves as expected: the median time is 65.6 s at 0.10, 53.2 s at 0.15, 41.4 s at 0.20 and 37.3 s at
  0.25 m/s (10% under the baseline). The mean speed stays below the setting because of turns and the start and
  stop. 0.25 m/s is the envelope limit, and had 9 recoveries in one drive; the baseline cost 4 s more per drive.
  Nothing here argues for changing the 0.20 m/s cruise.
- **Goal tolerance** moves the end error, as it should: 0.06 m at 0.10, 0.21 to 0.25 m at the baseline, 0.39 m at
  0.40. At 0.10 m the robot hunted around the goal (30 recoveries over the configuration, one failed drive). At
  0.40 m all 8 drives succeeded and were slightly faster (39.5 s), but it stops up to 0.4 m short, which matters for
  a camera view of a target. 0.25 m stays the compromise.
- **The baseline held.** It had no failed drive and no recovery. Only speed 0.15 and goal tolerance 0.40 matched
  that, and speed 0.15 is 12 s slower per drive. Tolerance 0.40 is 2 s faster but stops further from the goal.
  No setting beat the baseline clearly, so `nav2.yaml` is unchanged.

## Limits of this evidence

- **4 drives per route per configuration.** One failed drive is not a result. Four failures were single drives with
  0 recoveries (speed 0.10 aisle A, speed 0.25 open floor, inflation 0.7 open floor) or one drive with recoveries
  (tolerance 0.10 open floor, return leg): they may come from the parameter, from the state the previous drive left
  the robot in, or from chance. Only the inflation 0.3 failures are consistent (4 of 4 on one route, the same
  symptom each time).
- Drives run in sequence on one simulation, so a failed drive can leave the next start worse. One start could not
  be reached after the 0.3 m failures and was skipped (inflation 0.3, aisle A out), so that configuration has 7
  drives, not 8.
- Two routes in one empty-aisle layout. No people, no moving obstacles, no mission (30-D covers those).
- The end error is the AMCL pose, so it carries the localisation error as well.
- Time depends on the simulator speed; compare configurations with each other, not with another machine.

## Edge cases and how they are tested

Tests: `src/vlm_nav/test/test_nav_sweep.py` (30 tests, no ROS needed). The measuring loop lives in
`vlm_nav/nav_sweep.py` (`run_sweep`) behind a small robot interface; the probe (`scripts/runtime/nav_sweep_probe.py`)
only adapts it to Nav2, and the tests use a fake robot.

| Area | Edge case | What is expected |
|---|---|---|
| Spec | Baseline differs from `nav2.yaml` (speed, tolerance, both inflations) | Test fails: the sweep would not measure the real baseline |
| Spec | A speed above the envelope limit | Refused |
| Spec | Baseline not among the swept values; duplicate, negative or empty value lists | Refused |
| Spec | Unknown or missing key; no routes; two routes with one id; repeats 0 or not a whole number | Refused |
| Plan | Baseline first, one factor changed per configuration, never the baseline twice | 8 configurations |
| Plan | Each route driven out and back; the return starts where the outbound ended | 8 drives per configuration |
| Numbers | Clean drive | Time, path, mean and peak speed, end error, closest return as computed |
| Numbers | Failed drive with no end pose | `success` false, end error `None`, still counted |
| Numbers | Collision monitor active | Seconds counted, not just flagged |
| Numbers | Odometry spike while speeding up (first 3 s) | Not in the peak speed |
| Numbers | No samples; a single sample | Zeros, no division by zero |
| Numbers | Lidar saw nothing | Closest distance `None` |
| Summary | Failed drives among successful ones | Medians use successes only; recoveries summed over all |
| Summary | Every drive of a configuration failed | No medians; the table shows "-" |
| Table | Skipped drives | Listed under the table; section absent when none |
| Loop | Robot not at the start | Repositioned with the baseline settings before the drive |
| Loop | Start cannot be reached | Drive skipped and recorded, not measured; the sweep goes on |
| Loop | Each drive or skip | Results saved at once, so a crash loses nothing finished |
| Loop | `only` filter | One configuration runs |
| Loop | A drive raises | Baseline settings set again, the error still surfaces, finished drives already saved |

Not unit-tested: the Nav2 calls themselves (the parameter services, the action client, the scan and odometry
callbacks). They were checked live: the full sweep, then a one-configuration trial after the loop was moved out of
the probe (4 of 4 succeeded), and the three parameters were read back at the baseline afterwards.

## Run it again

```bash
python3 scripts/runtime/nav_sweep.py --plan                       # list the drives, no motion
python3 scripts/runtime/nav_sweep.py --out artifacts/benchmark/nav-sweep-<date>   # about 65 minutes
```

The robot must be at the dock and the simulation profile up; the script drives the robot.
Tests of the spec and the numbers: `src/vlm_nav/test/test_nav_sweep.py`.
