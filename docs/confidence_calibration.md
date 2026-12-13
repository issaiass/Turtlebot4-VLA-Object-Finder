# Does the model's confidence mean anything? (plan 34-CC)

The mission classification (`classify.py`) asks the model for a label and a confidence from 0 to 1 and confirms a label
at `CONFIRM_THRESHOLD = 0.75`. The comment in `classify.py` already says the confidence is self-reported. This measures
how far it can be trusted.

## Method

`python3 scripts/runtime/confidence_calibration.py --out artifacts/benchmark/confidence-2026-12-12 --repeat 3`

The 26 labelled frames of `artifacts/labelled/` (11 with a red chair: clear, partly hidden or at the edge; 15 without:
no chair, blue chair, red object that is not a chair, yellow box), truth from `attribute_eval.json`. Each frame goes
through the real classification prompt (label: red chair) three times at temperature 0 against the running model. A
frame with no listed object counts as confidence 0. Report: `artifacts/benchmark/confidence-2026-12-12/confidence.md`.

## Result (78 answers)

| Confidence given | Answers | Red chair really in view | Share right |
|---|---|---|---|
| 0.0 (none listed) | 30 | 6 | 0.20 |
| 0.85 | 7 | 0 | 0.00 |
| 0.98 | 41 | 27 | 0.66 |

| Threshold | TP | FP | FN | TN | Precision | Recall |
|---|---|---|---|---|---|---|
| 0.5, 0.75 or 0.85 | 27 | 21 | 6 | 24 | 0.56 | 0.82 |
| 0.9 or 0.98 | 27 | 14 | 6 | 31 | 0.66 | 0.82 |

- **The confidence has three values.** The model gave 0.85 or 0.98 whenever it listed the chair. The number does not
  grade: a 0.98 is right two times in three, and the 0.85 answers (3 frames) were all wrong.
- **It is confident about decoys.** Frames h02, h03, h05 and h09 (no red chair) got 0.98 on every answer; h04, h06 and h07
  got 0.85 or 0.98. Whole-frame classification does not separate a red chair from the decoys.
- **Repeatable.** 25 of 26 frames gave the same answer all three times (h07 gave 0.85 once, 0.98 twice).
- **0.75 corresponds to no accuracy.** Every threshold between 0.01 and 0.85 gives the same decisions. The threshold
  only separates "the model listed it" from "it did not". The intended accuracy was never stated, so the honest
  statement is: at 0.75 the whole-frame answer has precision 0.56 and recall 0.82 on this set.

## Decision

Threshold **left at 0.75**. Moving it to 0.9 would remove the 0.85 answers (7 of the 21 false positives), but those are
three frames; the set is small and synthetic-world only, and the values are quantised, so 0.9 would be a guess at a
different gap. Not changed without more frames.

The agent path (the one that finds and stores sightings) does not use this number. It uses detect and confirm with a
description, which the attribute check scored at precision 1.00, recall 0.64 (`validation.md`, 2026-11-29). Only the
older mission classification stops depend on the 0.75.

## Limits

- 26 frames from one simulated warehouse and one object; 6 positives are hard cases (hidden or at the edge).
- Truth is by eye from the contact sheets, at frame level (a hidden chair counts as "in view").
- Three repeats at temperature 0 show repeatability, not independent samples.
- Confidence from token probabilities (as `similarity()` does) was not tried; it could give a graded value.
