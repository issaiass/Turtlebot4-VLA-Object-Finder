import pytest


@pytest.fixture(autouse=True)
def faces_not_blurred_unless_a_test_asks(monkeypatch):
    """Tests use stand-in photo files, and the dev OpenCV wheel has no face detector; test_privacy turns it on."""
    monkeypatch.setenv("BLUR_FACES", "0")
