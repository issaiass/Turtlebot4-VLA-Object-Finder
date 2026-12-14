# Fast open-vocabulary detector against the VLM (plan 34-OV)

Question: could a small open-vocabulary detector screen frames, so the VLM only looks at candidates?

## Method

- Detector: OWLv2 base, `google/owlv2-base-patch16-ensemble` (about 0.6 GB), query "a photo of a red chair", best box score per
  frame, on the RTX 5070 after three warm-up passes. Installed in its own venv (`.venv-owl`, torch and
  transformers), not in the project: `scripts/runtime/owl_benchmark.py`.
- Frames: the 26 labelled frames of `artifacts/labelled` (11 with a red chair, 15 without; truth from `attribute_eval.json`),
  the same as `docs/confidence_calibration.md`. Results: `artifacts/benchmark/owl-2026-12-12/owl.json`.
- VLM: the mission classification prompt, frame counted as found when two of three answers are at 0.75 or more.

## Reproducing it

The venv is `.venv-owl` in the project folder (git-ignored and left out of the Docker build context), separate from the project
`.venv` on purpose: it adds torch with CUDA (about 6 GB) and changes `huggingface-hub`. Make it from the pinned versions in
`scripts/runtime/requirements-owl.txt`:
`uv venv .venv-owl --python 3.12 && uv pip install --python .venv-owl/bin/python -r scripts/runtime/requirements-owl.txt`,
then run `scripts/runtime/owl_benchmark.py` with `.venv-owl/bin/python`. The weights (about 0.6 GB) download
from Hugging Face on the first run. A container was considered and not built (plan 34.9, later option): it would only
pay off if OWLv2 or another heavy detector were adopted, or if others needed to rerun the comparison.

## Results

| | OWLv2 | VLM |
|---|---|---|
| Latency per frame | median 0.139 s, max 0.21 s | median about 0.24 s (8 frames, one cold at 3.2 s) |
| GPU memory | 0.8 GB peak | already loaded |
| Ranking quality (AUC, 11 positives vs 15 negatives) | 0.73 | not a score (three values) |
| Red chair frames found (of 11) | 11 at score 0.14, 8 at 0.25, 6 at 0.35 | 9 |
| Frames without a red chair passed (of 15) | 11 at 0.14, 9 at 0.25, 2 at 0.35 | 7 |

OWLv2 gives a graded score, which the VLM does not, but it does not separate the chair from the decoys well: the
frames with a blue chair or a red object score 0.26 to 0.37, as high as partly hidden real chairs (0.14 to 0.27). Any
threshold that keeps every red chair (0.14) lets 11 of 15 empty frames through. To pass most empty frames out the
threshold has to be 0.35, which loses 5 of 11 chairs.

## Decision (34-OV.3): do not screen with OWLv2

At full recall OWLv2 rejects 4 of 15 empty frames. Each rejection saves a VLM call of about 0.24 s, so the saving is
about 0.06 s per frame on this mix, while every frame pays 0.14 s. Net: slower, plus 0.8 GB of GPU and a second model
to keep. The VLM is already fast on this GPU; the search time is spent driving, not looking.

Not tested, and the decision could change: a larger or fine-tuned detector, a GPU shared with other work, a robot with
a weaker GPU than this one, or the box from OWLv2 used for localisation instead of screening.

## Limits

- 26 frames, one simulated world, one object; 4 of the positives are hidden or at the edge.
- VLM latency from 8 frames, not a controlled benchmark; OWLv2 from 26 after warm-up.
- One query phrase for OWLv2; other phrasings were not tried.
