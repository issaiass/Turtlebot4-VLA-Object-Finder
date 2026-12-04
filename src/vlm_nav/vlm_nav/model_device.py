"""Where the model server holds the loaded model: GPU or CPU, read from Ollama's /api/ps.

After a host reboot the server was once found serving from the CPU with the GPU visible (2026-12-04): replies
took about 40 s instead of 0.3 s, and a mission ran 27 minutes without finding anything.
"""
import json
import urllib.request

MIN_GPU_SHARE = 0.9  # less of the model than this on the GPU counts as running on the CPU


def share_on_gpu(payload):
    """The smallest GPU share (0 to 1) among the loaded models in an /api/ps reply; None when none is loaded."""
    shares = [
        float(model.get("size_vram") or 0) / float(model["size"])
        for model in payload.get("models") or []
        if model.get("size")
    ]
    return min(shares) if shares else None


def read_gpu_share(base_url, timeout=10.0):
    """Ask the model server. Raises OSError when it cannot be reached or does not answer with JSON."""
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/api/ps", timeout=timeout) as reply:
            return share_on_gpu(json.loads(reply.read()))
    except (ValueError, AttributeError, TypeError) as error:
        raise OSError(f"unreadable model server reply: {error}") from error
