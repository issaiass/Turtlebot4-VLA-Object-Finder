import pytest

from vlm_nav.auth import Login, RateLimiter, Sessions, hash_pin, lan_only, session_cookie, verify_pin
from vlm_nav.reasons import RejectedInput, PIN_INVALID, PIN_RATE_LIMITED


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_pin_is_stored_as_hash_not_plain_text():
    stored = hash_pin("482913")
    assert "482913" not in stored
    assert verify_pin("482913", stored)
    assert not verify_pin("000000", stored)


@pytest.mark.parametrize("pin", ["123", "x" * 65])
def test_pin_length_is_enforced(pin):
    with pytest.raises(ValueError):
        hash_pin(pin)


def test_sixth_failed_attempt_in_a_minute_is_throttled():
    clock = Clock()
    login = Login(hash_pin("482913"), Sessions(clock=clock), RateLimiter(limit=5, window=60, clock=clock))
    for _ in range(5):
        with pytest.raises(RejectedInput) as error:
            login.attempt("10.0.0.5", "000000")
        assert error.value.code == PIN_INVALID
    with pytest.raises(RejectedInput) as error:
        login.attempt("10.0.0.5", "482913")  # correct PIN is still throttled
    assert error.value.code == PIN_RATE_LIMITED
    clock.now = 61.0
    assert login.attempt("10.0.0.5", "482913")


def test_rate_limit_is_per_client():
    clock = Clock()
    limiter = RateLimiter(limit=1, window=60, clock=clock)
    limiter.record_failure("10.0.0.5")
    limiter.check("10.0.0.6")  # another client is not affected


def test_session_expires_and_can_be_revoked():
    clock = Clock()
    sessions = Sessions(ttl_seconds=10, clock=clock)
    token = sessions.create()
    assert sessions.valid(token)
    clock.now = 11.0
    assert not sessions.valid(token)
    fresh = sessions.create()
    sessions.revoke(fresh)
    assert not sessions.valid(fresh)
    assert not sessions.valid(None)


def test_a_session_valid_when_a_run_begins_lasts_through_it_without_being_used():
    clock = Clock()
    sessions = Sessions(ttl_seconds=10, clock=clock)
    token = sessions.create()
    clock.now = 9.0
    run = sessions.hold()
    clock.now = 500.0
    assert sessions.valid(token)
    sessions.release(run)
    clock.now = 511.0
    assert not sessions.valid(token)


def test_an_idle_session_ends_when_the_run_is_over():
    clock = Clock()
    sessions = Sessions(ttl_seconds=10, clock=clock)
    token = sessions.create()
    run = sessions.hold()
    clock.now = 500.0
    sessions.release(run)
    assert not sessions.valid(token)


def test_a_login_that_expired_before_the_run_is_not_brought_back():
    clock = Clock()
    sessions = Sessions(ttl_seconds=10, clock=clock)
    token = sessions.create()
    clock.now = 11.0
    sessions.hold()
    assert not sessions.valid(token)


def test_logout_ends_a_session_during_a_run():
    sessions = Sessions(ttl_seconds=10, clock=Clock())
    token = sessions.create()
    sessions.hold()
    sessions.revoke(token)
    assert not sessions.valid(token)


def test_overlapping_runs_hold_until_the_last_one_ends():
    clock = Clock()
    sessions = Sessions(ttl_seconds=10, clock=clock)
    token = sessions.create()
    first, second = sessions.hold(), sessions.hold()
    sessions.release(first)
    clock.now = 50.0
    assert sessions.held and sessions.valid(token)
    sessions.release(second)
    assert not sessions.held


def test_cookie_is_http_only_secure_and_strict():
    cookie = session_cookie("abc", 1800)
    for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=1800"):
        assert flag in cookie


@pytest.mark.parametrize(
    "address,expected",
    [
        ("192.168.1.20", True),
        ("10.0.0.5", True),
        ("127.0.0.1", True),
        ("8.8.8.8", False),
        ("not-an-ip", False),
    ],
)
def test_only_lan_addresses_are_accepted(address, expected):
    assert lan_only(address) is expected
