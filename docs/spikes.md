# Spikes (epic 0)

## Spike A: action validity of the instruct model (story 0.2)

Script: `scripts/spikes/spike_action_validity.py`. Output: `artifacts/spike_a.json` (local, not committed).

Setup: `qwen3-vl:4b-instruct` in the pinned Ollama container, temperature 0, JSON output,
50 fixed situations built from 5 instructions x 3 landmark states x 4 last results.

| Measure | Result |
|---|---|
| Valid answers (JSON, known action, correct arguments, legal in the state) | **49 / 50 (98%)** |
| Median latency per answer | 0.13 s |
| Answers in my hand-written acceptable set | 24 / 50 (48%) |

What the acceptance number does and does not mean:

- The acceptable sets were written by hand and are too narrow. Examples the model chose that are
  defensible: `look` after a navigation failure, `goto_landmark` after a missed view.
- The last-result text said "target found" without naming the target, so some `finish` answers
  had too little information. The spike needs specific result text before its acceptance
  number is meaningful.
- The model chose `finish` six times. Five of them were in a state where the instruction still had
  steps left (for example, "find the girl sitting on the green chair" with no landmarks). This is a
  premature-finish risk. Epic 2 must check finish against the success criteria, not trust the
  model.

Conclusion for the gate: the validity rate passes the threshold in story 0.2 (validity is the gated
measure). The premature-finish behaviour does not pass and must be handled by code in epic 1 and 2.

## Spike B: Mem0 fit (story 0.3), source review only

Method: read the `mem0ai` 2.2.1 wheel (downloaded, not installed). **Not run.**

- Images: Mem0 turns an image into a **text description** with a vision LLM
  (`utils.get_image_description`), then stores the text. It does not store image embeddings, so it
  cannot answer "the photo of the green chair" by visual similarity on its own.
- Local models: an Ollama extra exists (`ollama>=0.3.0`), so a local LLM is possible.
- Vector store: `qdrant-client` is a core dependency. A local Qdrant store is possible.
- Telemetry: `posthog` is a core dependency. It must be disabled for offline use. Not verified.
- Embeddings: the default embedder path was not confirmed as local; it must be set explicitly.

Conclusion: Mem0 suits text memory (operator notes, preferences) with a local LLM and Qdrant.
It does not replace a photo similarity index. Photo search needs its own image-embedding index plus
the VLM caption stored beside each photo.

## Spike C: image embedding (story 0.3), measured on synthetic frames

Model: `Qdrant/clip-ViT-B-32-vision` through `fastembed` (ONNX, no PyTorch). Approved 2026-11-26.
Output: `artifacts/spike_c.json`.

| Check | Cosine |
|---|---|
| Same photo, run again | 1.0000 (deterministic, 512 dimensions) |
| Near-duplicate (noise ±8 per channel) | 0.9907 |
| Different photo (synthetic) | 0.9583 |

Conclusion: deterministic and ranks the near-duplicate first. The margin between the near-duplicate
and a different photo is only 0.03 on synthetic frames, so this is not yet evidence for real warehouse
photos. The next check uses recorded frames from the simulator before the index is trusted.

## Decision: memory partition (operator answer 2026-11-26)

| Memory | Holds | Store | Why |
|---|---|---|---|
| Landmarks and task state | exact poses, names, pose of each find | plain JSON store in the mission folder | exact values; never summarised by a model |
| Photo memory | image embedding, VLM caption, labels, verdicts, pose, SHA-256 | local Qdrant collection (embedding + payload) | similarity search plus exact metadata |
| Text memory (operator notes, preferences) | short notes and preferences | Mem0 with the local Ollama model and a local Qdrant store, telemetry off | text is Mem0's strength; kept separate from robot state |

Mem0 is used only for the third row. Telemetry is disabled and its embedder set explicitly; both are to
be verified when the Mem0 spike runs (not yet run).

## Spike D: robot skills in simulation (story 0.4)

Blocked: the ROS image build has not finished, so no simulation has run.
