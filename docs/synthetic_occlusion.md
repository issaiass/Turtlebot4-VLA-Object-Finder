# Synthetic frames of a partly hidden chair (plan 34-SD)

The real labelled frames hold only a handful of partly hidden chairs (g02 to g04, f03 and a few more), which is why the
agent misses them (recall 0.64). 34-SD.1 makes many more in the simulator, with labels that are measured.

## How the frames are made (34-SD.1)

`scripts/dev/synth_occlusion.py` runs in the simulation container. It teleports the robot (Gazebo `set_pose`, no driving,
so nothing in navigation is exercised) to viewpoints around the red chair at (-1.0, 4.5), facing it, and puts a box
between them. Per viewpoint one reference frame is taken without the box and one per box position.

- Viewpoints: 5 bearings (chair to robot, -150 to -30 degrees: the open floor south of the chair) x 4 distances
  (2.0 to 3.5 m) x 2 headings (+-0.12 rad off the chair).
- Occluders: a low box (0.62 x 0.48 x 0.6 m, yellow, like the real yellow box) and a tall panel (0.5 x 0.5 x 1.3 m, grey),
  0.8 m in front of the chair, at 7 sideways offsets (-0.4 to +0.4 m).
- **Label:** `visible_share`: of the pixels that are red in the reference frame, the share still red with the box in
  place. Measured, not judged by eye. It also stores the robot pose, the occluder, the chair box in the reference frame
  and the depth image (`sNNNN_depth.npy`).
- The robot was put back at its spawn pose (-3.0, -1.0) afterwards.

Result: 560 frames in `artifacts/synthetic/` (git-ignored, like `artifacts/labelled/`): 465 partly hidden (visible share 0.05
to 0.95), 85 hidden (below 0.05), 10 clear. A trial at one bearing showed the labels agree with the pictures (0.92 for a
sliver covered, 0.01 for a chair fully behind the box).

## Limits

- **One chair pose and one background.** All frames show the same chair, the same shelves and the same floor. A model
  helped by them learns the scene, not occlusion; this is why 34-SD.2 must be judged on the real frames only.
- Two occluder shapes, both boxes with flat colour. Real hiding (people, pallets, hollow chairs) is messier.
- The red-colour mask would also count another red thing behind the box; none is in view in these frames.
- A box that covers the chair completely still counts as a frame with the chair present (visible share 0); whether that
  is a positive or a negative sample is decided in 34-SD.2.
- The simulator's own camera and lighting only; no noise.

## What the synthetic set shows (34-SD.2 and 34-SD.3)

`scripts/runtime/occlusion_eval.py` runs the agent's look step offline: detect, the complete-box rule, the identity
check (answers saved), then the depth step with the partly-hidden threshold as an option. Report, with the real and the
synthetic frames in separate tables and never pooled: `artifacts/benchmark/occlusion-2026-12-13/occlusion.md`.

Note on "adding the synthetic set": the VLM is not trained here, so the set is used to tune the one rule that depends
on it (`OCCLUSION_REGION_SHARE`, 0.15), and the real frames are the test.

| | Real frames (26) | Synthetic frames (560) |
|---|---|---|
| Current rule (0.15) | precision 1.00, recall 0.55 (6 of 11) | 110 accepted right, 1 accepted wrong, 28 refused as hidden |
| Rule off (1.01) | the same | 110 right, **26 wrong** |
| Looser (0.3 / 0.6) | the same | 6 / 13 wrong |
| Tighter (0.05) | the same | the same as 0.15 |

- **The 0.15 threshold stays.** On the synthetic frames it keeps wrong placements at 1 against 26 with the rule off, and
  a tighter setting gains nothing. On the real frames no setting changes anything, so there is no recall "after" different
  from "before": 0.55 in both. (`validation.md` says 0.64 for 2026-11-29; that run skipped the complete-box rule, and
  the refused frame f06 was counted as accepted. 0.55 is the same agent with the rule applied.)
- **The depth rule is not where recall is lost.** 421 of 560 synthetic frames never reach it. The stages before it stop
  them: the chair 50 to 95% visible is described as "red rectangular object", "red L-shaped object" or "red vertical object" and
  the identity check does not confirm it (115 of 242 frames in that range); below 25% visible it is mostly not found at
  all. Fully hidden chairs (85) are never accepted, which is right.
- **Wrong sightings come from the hidden part.** With the rule off, 26 partly hidden chairs are placed more than 0.5 m
  off; the rule refuses them and asks for another view, which is the intended behaviour.
- A frame the rule refuses costs a closer look in the agent, not the mission; the benchmark's partly hidden cases
  were not rerun for this.

Open (plan 34-SD.4, later option): the identity check on a partly visible chair. It is a prompt and rule change that
has to be checked on the decoy frames too, so it is not made here.

Limits: one chair, one background, two box shapes; the real set has only 11 positives, so recall 0.55 is 6 of 11 and moves
by 0.09 per frame.

## A second look at a refused chair (34-SD.4, tried 2026-12-14): not adopted

Idea: when the identity check refuses a candidate, ask once more with a question that says something in front may hide
part of the object ("Say what the whole object is, judging from the parts you can see... Do not name the thing that hides
it"). `InferenceClient.confirm(..., partly_hidden=True)`; `occlusion_eval.py infer --second-look` runs it after a refusal.
The default is unchanged: the second look is **off** and nothing in the agent calls it.

Result on the 26 real labelled frames (`artifacts/benchmark/second-look-2026-12-14/real_infer.json`, threshold 0.15):

| | TP | FP | FN | TN | Precision | Recall |
|---|---|---|---|---|---|---|
| Identity check as it is | 6 | 0 | 5 | 15 | 1.00 | 0.55 |
| With the second look | 6 | **1** | 5 | 14 | **0.86** | 0.55 |

- **No chair was recovered** (recall stays 6 of 11) and **one decoy was accepted**: frame h09, which holds no red chair, was
  described as "red chair" in the second look. That is the failure this check exists to prevent, so the idea is dropped.
- Only 1 of the 26 real frames reached the second look at all. The refused chairs are mostly refused earlier (not found, or
  the box is cut by the frame edge), not at the identity check, so more work on this step would reach few frames.
- The run on the 560 synthetic frames was started and stopped after 35 frames: the real result already decided it, and
  a result that could only add synthetic recall would not outweigh a decoy accepted on real frames.
- 34-SD.4 stays a later option; the remaining ideas (a detection prompt for partly hidden objects, more real frames of
  hidden chairs) need real frames first: 11 positives are too few to tell small gains apart.
