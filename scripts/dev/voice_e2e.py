#!/usr/bin/env python3
"""Plan epic 3: Spanish and English end-to-end voice test against the audio service (Piper speaks, Whisper listens).

Each mission sentence is spoken by Piper (/speak), optionally mixed with noise, and sent back to Whisper (/transcribe)
with the language left open (en,es). Reported per sentence: the transcript, the language Whisper chose, word error rate
(WER), and the time of each call. The audio is synthetic, one voice per language: it tests the pipeline and the
language choice, not a microphone, a room or an accent.

  python3 voice_e2e.py --out DIR [--url http://127.0.0.1:8090] [--snr-db 10] [--gateway https://HOST:8443 --pin PIN]
With --gateway the clean clips also go through the gateway's /api/voice/transcribe (the path the web page uses).
"""
import argparse
import io
import json
import re
import ssl
import statistics
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

SENTENCES = {
    "en": ["Find the blue barrel and take a photo.", "Go to the red chair next to the shelf.",
           "Check the yellow box near the loading door.", "Look for a green crate and tell me where it is.",
           "Search the warehouse for a pallet.", "Return to the start position.",
           "Stop and wait for my approval.", "Count the chairs in the main corridor.",
           "Is there a person standing near the exit?", "Photograph every box on the left side."],
    "es": ["Encuentra el barril azul y toma una foto.", "Ve a la silla roja junto a la estantería.",
           "Revisa la caja amarilla cerca de la puerta de carga.", "Busca una caja verde y dime dónde está.",
           "Recorre el almacén buscando una paleta.", "Vuelve a la posición inicial.",
           "Detente y espera mi aprobación.", "Cuenta las sillas del pasillo principal.",
           "¿Hay una persona de pie cerca de la salida?", "Fotografía todas las cajas del lado izquierdo."],
}
SEED = 7


def post(url, data, content_type, headers=None, context=None, timeout=300):
    request = urllib.request.Request(url, data=data, headers={"Content-Type": content_type, **(headers or {})})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            return response.status, response.read(), time.perf_counter() - start
    except urllib.error.HTTPError as error:
        return error.code, error.read(), time.perf_counter() - start


def words(text):
    return re.sub(r"[^\w\s]", " ", text.lower()).split()


def wer(reference, hypothesis):
    ref, hyp = words(reference), words(hypothesis)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        previous, row[0] = row[0], i
        for j, h in enumerate(hyp, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (r != h))
    return row[-1] / (len(ref) or 1)


def add_noise(wav_bytes, snr_db, rng):
    with wave.open(io.BytesIO(wav_bytes)) as src:
        params, frames = src.getparams(), src.readframes(src.getnframes())
    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float64)
    power = float(np.mean(samples ** 2)) or 1.0
    noise = rng.normal(loc=0.0, scale=np.sqrt(power / 10 ** (snr_db / 10)), size=samples.shape)
    out = np.clip(samples + noise, a_min=-32768, a_max=32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as dst:
        dst.setparams(params)
        dst.writeframes(out.tobytes())
    return buffer.getvalue()


def duration_s(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as src:
        return src.getnframes() / src.getframerate()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8090")
    parser.add_argument("--out", required=True)
    parser.add_argument("--snr-db", type=float, default=10.0)
    parser.add_argument("--gateway")
    parser.add_argument("--pin")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    health = json.loads(urllib.request.urlopen(args.url + "/health", timeout=10).read())
    gateway_headers, context = {}, None
    if args.gateway:
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        jar = urllib.request.HTTPCookieProcessor()
        opener = urllib.request.build_opener(jar, urllib.request.HTTPSHandler(context=context))
        opener.open(urllib.request.Request(args.gateway + "/api/login", data=json.dumps({"pin": args.pin}).encode(),
                                           headers={"Content-Type": "application/json"}), timeout=30)
        cookie = "; ".join(f"{c.name}={c.value}" for c in jar.cookiejar)
        gateway_headers = {"Cookie": cookie}
    rows = []
    for language, sentences in SENTENCES.items():
        for text in sentences:
            status, wav, speak_s = post(args.url + "/speak", json.dumps({"text": text, "language": language}).encode(),
                                        "application/json")
            if status != 200:
                rows.append({"language": language, "text": text, "error": f"speak {status}"})
                continue
            for condition, audio in (("clean", wav), (f"noise {args.snr_db:g} dB", add_noise(wav, args.snr_db, rng))):
                status, body, listen_s = post(args.url + "/transcribe?languages=en,es", audio, "audio/wav")
                reply = json.loads(body)
                row = {"language": language, "condition": condition, "text": text,
                       "speak_s": round(speak_s, ndigits=3), "audio_s": round(duration_s(audio), ndigits=2),
                       "listen_s": round(listen_s, ndigits=3), "status": status}
                if status == 200:
                    row.update(transcript=reply["text"], heard_language=reply["language"],
                               confidence=reply["confidence"], wer=round(wer(text, reply["text"]), ndigits=3))
                else:
                    row["error"] = reply.get("error", {}).get("code")
                if args.gateway and condition == "clean":
                    status, body, via_s = post(args.gateway + "/api/voice/transcribe?languages=en,es", audio,
                                               "audio/wav", gateway_headers, context)
                    row["gateway_status"], row["gateway_s"] = status, round(via_s, ndigits=3)
                    if status == 200:
                        row["gateway_transcript"] = json.loads(body).get("text")
                rows.append(row)
                print(language, condition, row.get("wer"), row.get("heard_language"), row["listen_s"], flush=True)
    summary = {}
    for language in SENTENCES:
        for condition in sorted({r["condition"] for r in rows if "condition" in r}):
            group = [r for r in rows if r.get("language") == language and r.get("condition") == condition]
            ok = [r for r in group if r["status"] == 200]
            if not group:
                continue
            summary[f"{language} {condition}"] = {
                "clips": len(group), "transcribed": len(ok),
                "mean_wer": round(statistics.mean(r["wer"] for r in ok), ndigits=3) if ok else None,
                "exact": sum(1 for r in ok if r["wer"] == 0),
                "language_right": sum(1 for r in ok if r["heard_language"] == language),
                "median_listen_s": round(statistics.median(r["listen_s"] for r in group), ndigits=3),
                "median_rtf": round(statistics.median(r["listen_s"] / r["audio_s"] for r in group), ndigits=2)}
    (out / "voice_e2e.json").write_text(json.dumps({"health": health, "summary": summary, "rows": rows}, indent=1,
                                                   ensure_ascii=False) + "\n", encoding="utf-8")
    for name, value in summary.items():
        print(name, value)


if __name__ == "__main__":
    main()
