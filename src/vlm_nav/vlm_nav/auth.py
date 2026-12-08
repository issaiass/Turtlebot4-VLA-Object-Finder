"""PIN login, sessions, and rate limiting for the LAN gateway (plan epic 4).

- The PIN is stored only as a scrypt hash, never in plain text or in logs.
- A session is a random token in an HttpOnly, SameSite=Strict cookie with a time limit.
- Failed PIN attempts are counted in a sliding window per client address.
"""

import base64
import hashlib
import hmac
import secrets
import time
from collections import deque

from vlm_nav.reasons import RejectedInput, PIN_INVALID, PIN_RATE_LIMITED

OPERATOR = "operator"
REVIEWER = "reviewer"
SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_pin(pin):
    """Return a self-describing hash string: scrypt$salt$digest (base64)."""
    if not isinstance(pin, str) or not 6 <= len(pin) <= 64:
        raise ValueError("PIN must be 6 to 64 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, **SCRYPT, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_pin(pin, stored):
    """True when `pin` matches the stored scrypt hash. Never raises on a malformed hash."""
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
    except (AttributeError, ValueError):
        return False
    if scheme != "scrypt" or not isinstance(pin, str):
        return False
    digest = hashlib.scrypt(pin.encode(), salt=base64.b64decode(salt_b64), **SCRYPT, dklen=32)
    return hmac.compare_digest(digest, base64.b64decode(digest_b64))


class RateLimiter:
    """At most `limit` failed attempts per client in any `window` seconds."""

    def __init__(self, limit=5, window=60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._failures = {}

    def check(self, client):
        """Raise PIN_RATE_LIMITED when the client has too many recent failures."""
        now = self.clock()
        history = self._failures.setdefault(client, deque())
        while history and now - history[0] > self.window:
            history.popleft()
        if len(history) >= self.limit:
            raise RejectedInput(PIN_RATE_LIMITED, "Too many failed attempts. Wait a minute and try again.")

    def record_failure(self, client):
        """Count one failed PIN attempt for the client."""
        self._failures.setdefault(client, deque()).append(self.clock())


class Sessions:
    """Login sessions: random tokens with an expiry time.

    While a mission run is under way (`hold` to `release`), a session that was valid when the run began stays valid,
    so that Stop is not refused because the login ran out in the middle of a long mission. A session used during a
    run also gets a new expiry. A login that had already expired is not brought back.
    """

    def __init__(self, ttl_seconds=30 * 60, clock=time.monotonic):
        self.ttl, self.clock = ttl_seconds, clock
        self._tokens = {}
        self._roles = {}  # token -> "operator" or "reviewer"
        self._holds = {}  # one entry per run under way: its key -> when it began

    def create(self, role=OPERATOR):
        """Create a new session for a role and return its token."""
        token = secrets.token_urlsafe(32)
        self._tokens[token] = self.clock() + self.ttl
        self._roles[token] = role
        return token

    def role(self, token):
        """The role of a session: operator (may command the robot) or reviewer (read only); None when unknown."""
        return self._roles.get(token or "")

    def valid(self, token):
        """True when the token exists and has not expired."""
        expiry = self._tokens.get(token or "")
        if expiry is None:
            return False
        now = self.clock()
        starts = list(self._holds.values())
        if now > expiry and (not starts or expiry < min(starts)):
            self._tokens.pop(token, None)
            return False
        if starts:
            self._tokens[token] = max(expiry, now + self.ttl)
        return True

    def hold(self):
        """A run begins. Returns the key to give to release()."""
        key = object()
        self._holds[key] = self.clock()
        return key

    def release(self, key):
        self._holds.pop(key, None)

    @property
    def held(self):
        return bool(self._holds)

    def revoke(self, token):
        """End a session early (logout)."""
        self._tokens.pop(token or "", None)
        self._roles.pop(token or "", None)


class Login:
    """PIN check with rate limiting. Returns a session token or raises RejectedInput."""

    def __init__(self, pin_hash, sessions, limiter, reviewer_hash=None):
        self.pin_hash, self.sessions, self.limiter = pin_hash, sessions, limiter
        self.reviewer_hash = reviewer_hash  # optional second PIN for a read-only reviewer session

    def attempt(self, client, pin):
        """Check the rate limit, then the PIN. Returns a session token; a wrong PIN is recorded and refused.

        The operator PIN gives the operator role; the reviewer PIN, when one is set, gives the read-only reviewer role.
        """
        self.limiter.check(client)
        if verify_pin(pin, self.pin_hash):
            return self.sessions.create(role=OPERATOR)
        if self.reviewer_hash and verify_pin(pin, self.reviewer_hash):
            return self.sessions.create(role=REVIEWER)
        self.limiter.record_failure(client)
        raise RejectedInput(PIN_INVALID, "Wrong PIN.")


def session_cookie(token, max_age):
    """Set-Cookie value for a session: HttpOnly, Secure, SameSite=Strict, with a maximum age."""
    return f"vlm_session={token}; Max-Age={int(max_age)}; Path=/; HttpOnly; Secure; SameSite=Strict"


def lan_only(address):
    """True for private LAN and loopback addresses. Public addresses are refused for the gateway."""
    import ipaddress

    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


if __name__ == "__main__":
    # Print a PIN hash for PIN_HASH. The PIN is read from stdin so it stays out of shell history.
    import sys

    pin = sys.stdin.readline().rstrip("\n")
    print(hash_pin(pin))
