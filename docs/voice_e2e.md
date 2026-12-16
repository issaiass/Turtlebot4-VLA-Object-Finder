# Voice end to end: Spanish and English, memory and latency (plan epic 3)

Measured 2026-12-14 on the development machine (RTX 5070, 12 GiB), with the speech engine on the GPU
(`AUDIO_DEVICE=cuda`, Whisper `small`, Piper voices `en_US-lessac-medium` and `es_ES-davefx-medium`).

## What was tested

| Step | How | Script |
|---|---|---|
| Speech to text, both languages | 10 mission sentences per language are spoken by Piper, sent to Whisper with the language left open (`en,es`); clean and with white noise at 10 dB signal to noise | `scripts/dev/voice_e2e.py` |
| The gateway route the page uses | the 20 clean clips through `POST /api/voice/transcribe` with a PIN session | `voice_e2e.py --gateway` |
| Microphone capture in the page | Chromium with a fake microphone that plays a clip, the real page over HTTPS, "Hold to talk" held for the clip's length (`getUserMedia`, `MediaRecorder`, upload) | `scripts/dev/voice_capture_check.py` |
| GPU memory and latency with the vision model loaded | `nvidia-smi` per process; vision and speech alone and at the same time | `scripts/dev/voice_vram.py` |

Results: `artifacts/benchmark/voice-e2e-2026-12-14/` (`voice_e2e.json`, `voice_vram.json`, `browser_capture.json`).

## Result

| | Clips | Exact | Mean word error | Language right | Median time (audio 2 to 4 s) |
|---|---|---|---|---|---|
| English, clean | 10 | 10 | 0.0% | 10 of 10 | 0.21 s |
| English, noise 10 dB | 10 | 9 | 0.9% | 10 of 10 | 0.13 s |
| Spanish, clean | 10 | 9 | 1.1% | 10 of 10 | 0.23 s |
| Spanish, noise 10 dB | 10 | 7 | 5.4% | 10 of 10 | 0.14 s |

- **Through the gateway:** 20 of 20 clips transcribed, identical to the direct route, median 0.14 s.
- **In the page:** the English and the Spanish sentence were captured by the real page and arrived in the mission box
  with no word wrong (word error 0 for both).
- **Errors that matter:** "silla" (chair) came out "sitia" in Spanish, clean and with noise ("silla roja" became
  "sitia roca" in noise). A target word wrong is a different mission; the transcript is shown for the operator to read
  before the mission is created, which is what catches it. Other errors were small words ("Just look for...") and a
  cut-off word at the end ("carna").
- **Language choice:** right on 40 of 40 clips with no language given.

## GPU memory and latency with the vision model loaded

The only model on the GPU for reasoning and vision is Qwen3-VL 4B (Q4_K_M, Ollama), so "the reasoning model loaded" means
that one; no second text model is loaded.

| | Value |
|---|---|
| GPU in use, both loaded | 5.5 GiB of 12 GiB (Ollama server 4.3 GiB, speech engine 0.8 GiB, the rest the desktop and the simulator) |
| Vision call alone / with speech running | 0.22 s / 0.37 s |
| Speech call alone / with vision running | 0.12 s / 0.20 s |

Running both at once costs each about 0.1 to 0.15 s more; neither stops the other, and memory did not change during the run.
A voice command is therefore transcribed in well under a second even while the model is working.

## Limits

- **The audio is synthetic**: one clear voice per language, then white noise. It tests the pipeline and the language
  choice, not accents, a real microphone, a room, a phone, or speech from a person who hesitates. Whisper handles
  Piper's clean voice better than most real speech, so these error rates are an upper bound on quality.
- The fake microphone repeats its file, so the page check holds the button for the length of the clip; a held button
  longer than the clip records it twice (the first Spanish run showed this).
- **Real human speech** was tested earlier, in English only: 10 public recordings, word error 0.008 clean and 0.013 in white
  noise (docs/validation.md, 2026-11-28). **No real Spanish speech has been tested**; the Spanish results above are Piper's voice.
- The speech engine was on the CPU on 2026-11-28 and on the GPU now; the GPU run is the one measured here.
- WebRTC in the sense of a peer connection is not used: the page records with `MediaRecorder` and uploads the clip over
  HTTPS. What was checked is that capture and upload. A WebRTC stream is an optional item in the backlog (epic 3), not built.
- **Phone:** the owner tried the voice steps on a phone on 2026-12-14 and reported that they worked, in English and Spanish. No transcript, word error or time was recorded, so this is not a measurement.

Rerun: `./.venv/bin/python scripts/dev/voice_e2e.py --out DIR [--gateway https://HOST:8443 --pin PIN]`.
