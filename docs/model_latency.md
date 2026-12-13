# Model latency and memory on this machine (plan 29-E.1)

Measurement only: `scripts/runtime/model_latency.py` (result: `artifacts/benchmark/model-latency-2026-12-13/model_latency.json`).
It sets no limit and says pass or fail of nothing. The older figures in `docs/validation.md` ("Memory and latency") are for
the earlier backend (llama.cpp, Qwen2-VL-2B) on another host.

## Machine and model

| | |
|---|---|
| Host | Intel i7-9700F, 32 GB RAM, NVIDIA GeForce RTX 5070 (12 GiB), driver 595.71.05 |
| Model | `vlm` = Qwen3-VL 4B instruct, Q4_K_M, in Ollama 0.40.18 (llama.cpp runner), context 4096, flash attention on, KV cache q8_0, one request at a time, kept loaded |
| State | the simulation stack running and idle (no mission, no drive); model already loaded |

## Latency (warm, 40 calls each: 5 rounds over 8 real labelled frames)

| Call the agent makes | Median | 95th percentile | Slowest | Fastest |
|---|---|---|---|---|
| Detect: whole frame in, a box out | 0.33 s | 0.40 s | 0.44 s | 0.11 s |
| Identity check: a crop in, a description out | 0.18 s | 0.35 s | 0.47 s | 0.13 s |
| Similarity rating: text only, one digit out | 0.04 s | 0.09 s | 0.12 s | 0.03 s |

- Three runs of the same script gave medians of 0.33 to 0.34 s (detect), 0.17 to 0.23 s (identity) and 0.04 s (similarity):
  about 0.03 s of run-to-run spread on the first two, which is the precision of these numbers.
- Frames with no red chair (2 of the 8) end in "not found" and are in the figures; they are the fast ones.
- The first call after a long idle, and a cold model load, were not measured (the model stays loaded:
  `OLLAMA_KEEP_ALIVE=-1`). One earlier first call took 3.2 s.
- Each similarity call asks something new: the client remembers ratings it has seen (a first run of the script
  timed that cache, 0.0 s, and was discarded).

## Memory (model loaded, stack idle)

| What | Value | Note |
|---|---|---|
| GPU, whole card | 5777 of 12227 MiB used | two processes |
| GPU, the model runner | 4288 MiB | the model is 3.3 GB (`size_vram` 3.29 GB, all on the GPU), the rest is cache and buffers |
| GPU, another process | 816 MiB | not the model |
| Inference container, RAM | 8.5 GiB resident (peak 10.6 GiB) of its 12 GiB limit | `anon` 9.2 GB, file cache 0.6 GB; large for a model that sits on the GPU, not explained here |
| Application container | 0.95 GiB resident (peak 1.0 GiB) of its 1 GiB limit | **at its limit** |
| Simulation container | 1.08 GiB of 1.5 GiB | |
| Gateway, search, audio | 0.16, 0.15, 0.02 GiB | |
| Host | 19.4 of 32 GB used, 12.6 GB available | with other programs running |

## What this says, and does not

- On this machine one model call is a few tenths of a second, so a look (detect, then identity check) costs about half a
  second. Driving, not the model, sets the length of a mission.
- The inference container's RAM use alone is above 8 GB. **An 8 GB machine, the stated target in the README, is not
  shown to fit**; this measurement points the other way. Why Ollama holds 8.5 GiB of RAM with the model on the GPU is
  not investigated.
- The application container peaked at its 1 GiB limit. It did not fail in the runs so far, but it has no room.
- Not measured: latency during a drive or a mission (the GPU is shared with the simulator's rendering), a cold start,
  other models, the CPU-only profile, and a smaller machine. An on-robot computer (plan 29-E.2) is a later option and
  was not tested.
