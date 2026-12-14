# Relation accuracy of the vision model (plan 4.2)

Can the model be trusted to say which of two objects is on the left, or nearer? Measured on simulator frames where the
placement is known, so the truth is the placement and not a judgement of the picture.

## How (scripts/dev/relation_scenes.py, scripts/runtime/relation_eval.py)

- 60 scenes: a red box and a blue cylinder placed at random 2.0 to 4.5 m ahead of the robot and up to 1.1 m to each
  side (seed 11). A scene is kept only when the two differ by at least 0.5 m sideways **and** in distance, and both
  show at least 150 pixels of their colour. The robot does not move (Gazebo `set_pose`).
- Four questions per scene: which is further left, further right, closer, farther. The two names are asked in
  alternating order, so a preference for the first name cannot score.
- For comparison, the same relations from the colour masks and the depth image: what code could do with boxes and depth.
  It uses the colour masks, which are exact in this scene, so it is a ceiling for a detector, not a detector.

## Result (Qwen3-VL 4B Q4_K_M, 2026-12-14)

| Question | Right | Of | Gap under 1 m | Gap 1 m or more |
|---|---|---|---|---|
| Further left | 53 | 60 | 27 of 32 | 26 of 28 |
| Further right | 48 | 60 | 24 of 32 | 24 of 28 |
| Closer to the camera | 49 | 60 | 16 of 22 | 33 of 38 |
| Farther from the camera | 43 | 60 | 14 of 22 | 29 of 38 |
| **Left or right, both questions** | **101** | **120** (84%) | | |
| **Nearer or farther, both questions** | **92** | **120** (77%) | | |
| Mask centroids and depth (not the model) | 57 left/right, 59 nearer | 60 | | |

- Two mirrored questions (left, right) name different objects in 41 of 60 scenes; (closer, farther) in 50 of 60. A
  consistent model would be at 60: the model says "left" for one object and "right" for the same one.
- Chance is 50%. The model is better than chance on every question but far from the geometry, and it is worse when the
  objects are less than 1 m apart.
- Every question was answered in a valid form (60 of 60).

## What it means for the agent

- **The agent should not take a relation from the model.** Where a mission depends on "left of", "nearer than" or
  "between", compute it from the boxes and the depth (`project_box`, `objects3d`): that is exact to a few centimetres
  where the depth is (docs/depth_accuracy.md). Nothing in the agent asks the model for a relation today; this measurement is the
  reason not to start.
- The 3D object map (docs/objects3d.md) already holds the positions needed to answer a relation question without the model.

## Limits

Two objects with flat colours on one background, one robot pose, simulator lighting; a real warehouse is messier. 60
scenes, so 1 scene is 1.7 percentage points. Only left/right and nearer/farther were asked, not "on", "next to" or "behind"
(a partly hidden object). The result applies to this model and these prompts only.

Rerun: `docker compose cp scripts/dev/relation_scenes.py simulation:/tmp/` (and `depth_accuracy.py`, `synth_occlusion.py`), run
it in the simulation container, copy `rel/` to `artifacts/relation`, then
`python3 scripts/runtime/relation_eval.py --frames artifacts/relation --out artifacts/benchmark/relation-accuracy-DATE`.
The AprilTag board 2.2 m ahead of the default pose must be moved away first (`depth_bag_record.py` shows how).
