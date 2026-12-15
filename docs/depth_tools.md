# Depth as agent tools, a size check, and a depth-based side view

Three read-only tools the agent can use, a check that refuses a sighting of the wrong size, and a choice of which side to
look from when a nearer surface hides part of a candidate. Code: `vlm_nav/depth_tools.py` (numpy only), wired in
`agent_actions.py`, `agent_loop.py`, `robot_agent.py`, `agent_bridge.py` and `agent_client.py`.

## The tools

| Action | Arguments | Answer to the model |
|---|---|---|
| `measure_distance` | none | "2.50 m to what is ahead", or "nothing measurable ahead". The nearest tenth of the strip 40 pixels above the centre row and 20 either side: the floor in front of the robot is not "something ahead", and a thing lower than the camera (0.244 m) is not seen. |
| `check_clearance` | `meters` 0.2 to 3 | "the way ahead is clear for 1.5 m" or "blocked: something 1.20 m ahead, within 2 m". The strip is as wide as the robot (radius 0.33 m plus 5 cm) and the points that count are 8 cm to 1.2 m above the floor, in the base frame, so a low box is found. "unknown" when the image has no valid depth: it is never called clear then. |
| `query_3d_map` | `label` | The 3D objects with that label (docs/objects3d.md), nearest first, with position, height, distance and how often they were seen. |

They only read the sensors: the robot does not move, so none of them waits for the operator's approval. Each is also
available on the agent bridge (`GET /depth/distance`, `/depth/clearance?meters=`, `/depth/objects?label=`; token needed).

**They are off by default.** The operating envelope (`envelope.yaml`, approved limits) lists the actions the agent may use,
and these three are not in it. The model is offered a tool, and the loop accepts it, only when the envelope lists it and
the robot can do it. Adding them to `envelope.yaml` is a decision about the approved limits and is yours; nothing here
changes the benchmark until then.

## The size check before "found"

`size_plausible(label, width_m, height_m)` compares the measured box (docs/objects3d.md) with generous bounds for chair,
barrel, box, crate and cone (`SIZE_BOUNDS`); words with no bounds always pass. A sighting outside them is refused, with
the reason code `DEPTH_SIZE_IMPLAUSIBLE`, before it can be stored. Off by default: set `DEPTH_SIZE_CHECK=1` in `.env` and
recreate the gateway. The bounds were chosen from the simulated objects and ordinary sizes, not measured on many sightings,
and the benchmark was not run with the check on.

## The depth-based side view

When a candidate is refused and the better view is "from the side", `_side_look` now looks at the depth in the candidate's
box. If a nearer surface covers one side of it (`occluder_side`), the viewpoint on the other side comes first
(`far_side_first`): stepping away from the nearer surface moves it off the object. Otherwise the order is as before.

Checked offline on the 414 synthetic frames of docs/synthetic_occlusion.md that have a partly hidden chair with the
box clearly to one side (|lateral| of 0.1 m or more): the side is right in 230, not decided in 184 (the nearer surface is not
one-sided), and wrong in 0.

## Checked in simulation (2026-12-13)

`scripts/dev/depth_tools_probe.py` puts a 6 m wide panel and a low box (0.4 x 0.4 x 0.25 m) at 0.6 to 6 m from the camera
with `gz service`, and asks the bridge. Result and table: `artifacts/benchmark/depth-tools-2026-12-13/`.
- `measure_distance`: within 2 mm of the true distance at every distance (the simulated depth is exact, docs/depth_accuracy.md). The low box at 6 m is not seen
  above the floor line: the answer is "nothing measurable", as designed.
- `check_clearance` at 0.5, 1, 2 and 3 m: all 56 answers (2 objects, 7 distances, 4 lengths) match whether the object is
  nearer than the asked length; the nearest point is reported as the forward distance from the base (distance - 0.06 m).
- Unit tests: `test_depth_tools.py` (22).

## Benchmark with the tools offered and the size check on (2026-12-13)

Six scenarios, three trials each, through the gateway (`benchmark_live.py`), with the three tools listed in the envelope of the
running container and `DEPTH_SIZE_CHECK=1`. Result: `artifacts/benchmark/depth-tools-live-2026-12-13/`. **16 of 18 trials
passed** (the last full benchmark was 18 of 18 on 2026-12-05; position errors 0.10 to 0.42 m, limit 0.5 m).

| Scenario | Passed | Seconds per trial | Error (m) |
|---|---|---|---|
| blue-barrel-near | 3 of 3 | 423, 77, 84 | 0.32, 0.27, 0.32 |
| woman-sitting-on-chair | 3 of 3 | 866, 760, 611 | 0.30, 0.28, 0.42 |
| orange-cone-mid | 3 of 3 | 306, 409, 438 | 0.22, 0.28, 0.10 |
| yellow-box-far | 1 of 3 | 438 (paused), 600, 1794 (paused) | -, 0.32, - |
| green-crate-remote | 3 of 3 | 278, 31, 31 | 0.32, 0.40, 0.40 |
| red-chair-second-layout | 3 of 3 | 362, 392, 107 | 0.30, 0.41, 0.22 |

- **The model never used a depth tool** in the 18 missions (0 calls; 99 looks, 80 search steps, 16 remembers, 22 zone drives),
  and the size check never refused a sighting. So this run says that offering the tools and checking sizes did not break the
  easy cases; it says nothing about how well the model uses the tools.
- **The two failures** are both `yellow-box-far`. Trial 1: after "yellow box in view at (5.8, -0.9)" the model chose `stop`
  instead of `remember`, and the mission paused. Trial 3: navigation failures ("viewpoint unreachable") and the 40-step limit
  (43 steps, 1794 s). I do not know whether the extra line in the prompt that names the tools caused the `stop`: there is no control with
  this scenario and the tools off. One control trial of `blue-barrel-near` with everything off passed (0.27 m, 408 s).
- **Setup that was needed:** the application container ran with 2 GiB and run recording off. With the 1 GiB default, the agent bridge
  was killed (signal 9) in the first 7 missions, with the container at 890 to 950 MiB; recording off alone did not help. That is
  a finding about the stack, not about 10.4 (plan 29-E.3). `envelope.yaml` and `.env` in the repository were not changed.

## Control run (2026-12-14)

`yellow-box-far`, 3 trials, the same setup (2 GiB, recording off) but the tools not listed and the size check off:
**3 of 3 passed** (574, 634, 483 s; errors 0.32, 0.40, 0.41 m). Result: `artifacts/benchmark/control-yellow-box-2026-12-14/`.
With the tools on it was 1 of 3. Three trials against three cannot separate a cause from the simulator's run-to-run spread
(this scenario took 31 to 709 s on 2026-12-05), so it is a warning and not a finding. The two failures differ: one is a
model answer (`stop`), which the added prompt line could plausibly change; the other is a navigation failure with the step limit, which the
tools do not touch. The tools stay off by default, which is the safe state. To tell, run this scenario 10 or more times with each setting.

## On and off, 10 trials each (2026-12-14)

`yellow-box-far`, 10 trials per setting through the gateway, same machine and session, 2 GiB, recording off. Off: tools not
in the envelope, size check off. On: the three tools listed in the envelope of the running container, `DEPTH_SIZE_CHECK=1`.
Results: `artifacts/benchmark/depth-tools-onoff-off-2026-12-14/` and `depth-tools-onoff-on-2026-12-14/`.

| | Passed | Failed | Median time |
|---|---|---|---|
| Tools off | **9 of 10** | 1 wrong detection (7.7 m off) | 635 s |
| Tools on, size check on | **3 of 10** | 6 wrong detections (6.9 to 15.2 m off), 1 mission ended paused (navigation failures) | 513 s |

Together with the 1 of 3 on and 3 of 3 off of the earlier runs: on 4 of 13, off 12 of 13.

What the logs show (event lists and journals of all 20 missions):
- **The model called no depth tool in any of the 20 missions**, and the size check refused nothing (no
  `DEPTH_SIZE_IMPLAUSIBLE`). So no tool answer and no refusal explains the difference.
- **Seven of the eight failures have the same cause: the very first `look` reports a "yellow box" about 2 m from the start**
  (at (-0.9 to -1.8, -1.7)), the robot goes there, stores it and finishes. The real box is about 7.7 m away. That false
  first sighting happened in 1 of 10 trials with the tools off and 6 of 10 with them on. The passing trials all start with
  "no target in view" and search.
- The first `look` is the detector's answer on the first picture; the tools are not involved in it. What differs
  between the settings is the added prompt lines and the size check, and (an uncontrolled difference) the application and
  the gateway were restarted between the two runs. I did not find out why the false sighting is more frequent with the
  tools on, and I do not claim the tools cause it: Fisher's exact test on 9 of 10 against 3 of 10 gives p of about 0.02,
  but the setting and the restarts changed together.

Consequence: the tools stay **off** (they are not in the approved envelope, and the stack was put back to that state). Do not
list them in `envelope.yaml` until the cause is found. The next step is a run with the tools on, the prompt lines off, and
the other way round, and a look at what the first picture holds at (-1.7, -1.7) (a floor stripe is yellow and black).

## Where the false first sighting comes from (2026-12-14, no mission)

Two probes on the idle simulator with the tools off, the size check off and the approved envelope
(`scripts/dev/first_look_probe.py`, `scripts/dev/scan_offset_probe.py`; results in `artifacts/benchmark/first-look-probe-2026-12-14/`):
- **One look from the start pose, 10 looks at each of eight headings 45 degrees apart:** seven headings never saw a yellow
  box (0 of 10); one heading saw one **every time** (10 of 10). So the detector's answer to a given picture is steady; what
  changes is which picture it gets. That picture holds a tan cardboard carton on the floor and a yellow-and-black stripe.
- **The agent's own first look is a sweep of eight headings (`/scan`).** From the start pose, with the robot first turned
  by 0, 10, 20, 30 and 40 degrees, **12 of 15 sweeps** placed at least one "yellow box", at places that move with the offset
  (for example (-4.7, -1.0) and (-7.9, -5.5)). The real box is at (6, -1).
- **The benchmark sends the robot home by position only.** The heading at the start of a trial is not set and not recorded
  (at that time `/pose` returned x and y only; it now also returns the heading, see below).

What this does and does not show: the false sightings come from the detector on pictures of the warehouse (carton, yellow
uprights, floor stripe), they are frequent, and which headings the sweep covers depends on the start heading. It does **not**
explain the 9 of 10 against 3 of 10: these raw sightings are 12 of 15 in a sweep, yet only 1 of 10 missions with the tools
off stored one, so the agent's later checks (range, a second view) reject most of them, and I did not re-run those. I did
not test the prompt lines or the size check separately. The cause of the on/off gap is still open.

## Repeat with the start heading fixed (2026-12-14 and 2026-12-15)

The bridge's `/pose` now returns `yaw_deg`, and `benchmark_live.py --start-heading 0` turns the robot to that heading
after it gets home (within 5 degrees; every trial records the heading it started with). `yellow-box-far`, 10 trials per
setting, through the gateway; both arms were preceded by the same restart of the gateway and the application. Off: approved
envelope, size check off. On: the three tools in the envelope and `DEPTH_SIZE_CHECK=1`. Results:
`artifacts/benchmark/depth-tools-heading-off-2026-12-14/` and `depth-tools-heading-on-part2-2026-12-15/` (plus trials 1 and 2 of
the on arm, which exist only in the run log: the session was restarted and killed the run; the other 8 were run on 2026-12-15
with the same setting, which the containers had kept).

| | Passed | Failed | First look a false "yellow box" near (-1.8, -1.8) |
|---|---|---|---|
| Tools off | **8 of 10** | 2 wrong detections (6.8 and 6.9 m off) | 1 of 10 |
| Tools on, size check on | **5 of 10** | 4 wrong detections (7.8 to 7.9 m off), 1 ended paused (no target found) | 3 of 10 |

Start headings were -4.4 to 0.3 degrees in the off arm. Fisher's exact test: 8 of 10 against 5 of 10 gives p of about 0.35, so
this run alone does not separate the settings. Together with the first on/off run (9 of 10 against 3 of 10): **off 17 of 20,
on 8 of 20** (p about 0.008); false first look **2 of 20 against 9 of 20** (p about 0.03). The two runs differ in how the
start was controlled, so pooling them is a rough summary, not a clean estimate.

What this shows: fixing the start heading did **not** remove the effect. The tools-on setting still had a false first sighting
in 3 of 10 trials against 1 of 10 with the tools off, and the gap in passes is smaller than the first run but points the same
way. The start heading is therefore not the explanation. As before, the model called no depth tool and the size check refused
nothing, so the tools were not used; what differs between the arms is the three added lines in the prompt and the size check,
and I have not separated them. The mechanism is still unknown.

Decision: the tools stay **off** and out of `envelope.yaml`. The stack was put back to the defaults after the run (verified:
size check 0 in the gateway, no `measure_distance` in the container's envelope).

## Not done
- Why the false first sighting is more frequent with the tools on. The source of false sightings is found (the detector on
  warehouse pictures), the start heading is ruled out, and the difference between the settings is still not explained. A
  run with the prompt lines on and the size check off, and the other way round, would separate the two (not run).
- No live run of the side view (a partly hidden chair met by the robot); only the offline check above.
- Real camera noise: needs 10.5. A real depth image has holes and noise that this simulation does not.
