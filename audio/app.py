"""Audio container: speech to text (Whisper) and text to speech (Piper). Plan epic 5.

Endpoints:
  POST /transcribe   body: raw audio bytes (Content-Type audio/*); returns JSON {text, language, confidence}
  POST /speak        JSON {text, language}; returns audio/wav bytes
  GET  /health       JSON {ok, stt, tts}

The engine is injected. `WhisperEngine` is the real one and is NOT verified in this repo yet
(it needs the model download). Tests use `FakeEngine`.
"""

import os
from pathlib import Path
from dataclasses import dataclass

from flask import Flask, Response, jsonify, request

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 1000
ALLOWED_LANGUAGES = {"en", "es"}


@dataclass
class Transcript:
    text: str
    language: str
    confidence: float


class FakeEngine:
    """Deterministic engine for tests: the 'audio' is the UTF-8 text it contains."""

    def transcribe(self, audio, languages):
        text = audio.decode("utf-8", errors="replace").strip()
        return Transcript(text, languages[0] if languages else "en", 0.95 if text else 0.0)

    def synthesize(self, text, language):
        return b"RIFF....WAVEfake:" + language.encode() + b":" + text.encode("utf-8")


PIPER_VOICES = {
    "en": "en/en_US/lessac/medium/en_US-lessac-medium",
    "es": "es/es_ES/davefx/medium/es_ES-davefx-medium",
}
PIPER_BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"


def ensure_voice(language):
    """Path of the Piper model for `language`; downloads model and config into PIPER_DIR when missing."""
    import urllib.request

    folder = Path(os.environ.get("PIPER_DIR", "/voices"))
    folder.mkdir(parents=True, exist_ok=True)
    stem = PIPER_VOICES[language].split("/")[-1]
    model = folder / f"{stem}.onnx"
    for suffix in (".onnx", ".onnx.json"):
        target = folder / f"{stem}{suffix}"
        if not target.exists():
            url = PIPER_BASE_URL + PIPER_VOICES[language] + suffix
            with urllib.request.urlopen(url, timeout=300) as response:
                partial = target.with_suffix(target.suffix + ".part")
                partial.write_bytes(response.read())
                partial.rename(target)
    return model


class WhisperEngine:
    """Real engine: faster-whisper for transcription, Piper for speech. UNVERIFIED in this repo."""

    def __init__(self, model_size=None, device=None, compute_type="int8"):
        from faster_whisper import WhisperModel  # imported lazily: heavy dependency

        size = model_size or os.environ.get("STT_MODEL", "small")
        wanted = device or os.environ.get("AUDIO_DEVICE", "cpu")
        self.fallback_reason = None
        try:
            self.model = WhisperModel(size, device=wanted, compute_type="float16" if wanted == "cuda" else compute_type)
            self.device = wanted
        except (RuntimeError, ValueError) as error:
            # CUDA libraries or a GPU that cannot be used: keep speech working on the CPU and say why in /health.
            if wanted == "cpu":
                raise
            self.fallback_reason = str(error)
            self.model = WhisperModel(size, device="cpu", compute_type=compute_type)
            self.device = "cpu"

    def transcribe(self, audio, languages):
        import io

        segments, info = self.model.transcribe(io.BytesIO(audio), language=None, beam_size=1)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return Transcript(text, info.language, float(info.language_probability))

    def synthesize(self, text, language):
        """Speak `text` with the Piper voice for `language`. Returns WAV bytes."""
        import io
        import wave

        from piper import SynthesisConfig

        voice = self._voice(language)
        buffer = io.BytesIO()
        # Fixed settings: the same text gives the same audio every time (default noise made the words vary).
        fixed = SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0)
        with wave.open(buffer, "wb") as wav:
            voice.synthesize_wav(text, wav, syn_config=fixed)
        return buffer.getvalue()

    def _voice(self, language):
        """Load (once) and return the Piper voice. The voice file is downloaded the first time it is needed."""
        from piper import PiperVoice

        cache = getattr(self, "_voices", {})
        self._voices = cache
        if language not in cache:
            model = ensure_voice(language)
            cache[language] = PiperVoice.load(model, use_cuda=False)
        return cache[language]


def create_app(engine):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_AUDIO_BYTES

    @app.errorhandler(413)
    def too_large(_):
        return jsonify({"error": {"code": "AUDIO_TOO_LARGE", "message": "Audio is larger than 10 MB."}}), 413

    @app.get("/health")
    def health():
        return jsonify(
            {
                "ok": True,
                "stt": engine is not None,
                "tts": hasattr(engine, "synthesize"),
                "device": engine.device if hasattr(engine, "device") else None,
                "requested_device": os.environ.get("AUDIO_DEVICE", "cpu"),
                "fallback_reason": engine.fallback_reason if hasattr(engine, "fallback_reason") else None,
            }
        )

    @app.post("/transcribe")
    def transcribe():
        content_type = request.headers.get("Content-Type", "")
        if not content_type.startswith("audio/"):
            return jsonify({"error": {"code": "AUDIO_TYPE", "message": "Send audio/* content."}}), 415
        audio = request.get_data(cache=False)
        if not audio:
            return jsonify({"error": {"code": "TRANSCRIPT_EMPTY", "message": "No audio received."}}), 400
        languages = [lang for lang in request.args.get("languages", "en,es").split(",") if lang in ALLOWED_LANGUAGES]
        result = engine.transcribe(audio, languages or ["en"])
        if not result.text:
            return jsonify({"error": {"code": "TRANSCRIPT_EMPTY", "message": "No speech recognised."}}), 400
        if result.confidence < 0.5:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "TRANSCRIPT_LOW_CONFIDENCE",
                            "message": "Speech was unclear. Please repeat the mission.",
                        }
                    }
                ),
                400,
            )
        return jsonify({"text": result.text, "language": result.language, "confidence": result.confidence})

    @app.post("/speak")
    def speak():
        body = request.get_json(silent=True) or {}
        text, language = body.get("text", ""), body.get("language", "en")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            return (
                jsonify({"error": {"code": "TOOL_ARG_INVALID", "message": "text must be 1 to 1000 characters."}}),
                400,
            )
        if language not in ALLOWED_LANGUAGES:
            return jsonify({"error": {"code": "TOOL_ARG_INVALID", "message": "language must be en or es."}}), 400
        try:
            audio = engine.synthesize(text, language)
        except (OSError, RuntimeError) as error:  # voice missing or not downloadable: say so, do not crash
            return jsonify({"error": {"code": "SPEECH_UNAVAILABLE", "message": str(error)}}), 503
        return Response(audio, mimetype="audio/wav")

    return app
