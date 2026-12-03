import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("audio_app", ROOT / "audio" / "app.py")
audio_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audio_app)


@pytest.fixture
def client():
    return audio_app.create_app(audio_app.FakeEngine()).test_client()


def test_transcribe_returns_text_language_and_confidence(client):
    response = client.post(
        "/transcribe?languages=es,en", data="revisa el pasillo A".encode(), headers={"Content-Type": "audio/webm"}
    )
    body = response.get_json()
    assert response.status_code == 200
    assert body["text"] == "revisa el pasillo A" and body["language"] == "es" and body["confidence"] > 0.5


def test_non_audio_content_is_refused(client):
    assert client.post("/transcribe", data=b"x", headers={"Content-Type": "text/plain"}).status_code == 415


def test_empty_audio_is_reported_as_empty_transcript(client):
    response = client.post("/transcribe", data=b"", headers={"Content-Type": "audio/webm"})
    assert response.get_json()["error"]["code"] == "TRANSCRIPT_EMPTY"


def test_low_confidence_is_rejected_with_reason_code():
    class Unsure(audio_app.FakeEngine):
        def transcribe(self, audio, languages):
            return audio_app.Transcript("maybe", "en", 0.2)

    client = audio_app.create_app(Unsure()).test_client()
    response = client.post("/transcribe", data=b"mumble", headers={"Content-Type": "audio/webm"})
    assert response.get_json()["error"]["code"] == "TRANSCRIPT_LOW_CONFIDENCE"


def test_oversized_audio_is_refused(client):
    big = b"a" * (audio_app.MAX_AUDIO_BYTES + 1)
    assert client.post("/transcribe", data=big, headers={"Content-Type": "audio/webm"}).status_code == 413


def test_speak_returns_wav_and_validates_input(client):
    ok = client.post("/speak", json={"text": "hola", "language": "es"})
    assert ok.status_code == 200 and ok.mimetype == "audio/wav"
    assert client.post("/speak", json={"text": "", "language": "en"}).status_code == 400
    assert client.post("/speak", json={"text": "hi", "language": "fr"}).status_code == 400


def test_health_reports_engine_capabilities(client):
    body = client.get("/health").get_json()
    assert body["ok"] is True and body["stt"] is True and body["tts"] is True
    assert body["device"] is None  # the fake engine has no device; the real one reports cpu or cuda


def test_cuda_request_falls_back_to_cpu_and_says_why(monkeypatch):
    import sys
    import types

    calls = []

    class FakeWhisper:
        def __init__(self, size, device, compute_type):
            calls.append(device)
            if device == "cuda":
                raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))
    monkeypatch.setenv("AUDIO_DEVICE", "cuda")
    engine = audio_app.WhisperEngine()
    assert calls == ["cuda", "cpu"]
    assert engine.device == "cpu"
    assert "libcublas" in engine.fallback_reason
    health = audio_app.create_app(engine).test_client().get("/health").get_json()
    assert health["device"] == "cpu" and health["requested_device"] == "cuda"


def test_speak_reports_an_unavailable_voice_instead_of_crashing():
    class NoVoice(audio_app.FakeEngine):
        def synthesize(self, text, language):
            raise OSError("voice file could not be downloaded")

    response = audio_app.create_app(NoVoice()).test_client().post("/speak", json={"text": "hola", "language": "es"})
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "SPEECH_UNAVAILABLE"
