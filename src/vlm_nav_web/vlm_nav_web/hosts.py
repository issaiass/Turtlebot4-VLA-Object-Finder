"""Which Host headers the dashboard answers (no ROS imports, so it can be unit-tested).

The dashboard has no login and listens on this computer only. A web page from elsewhere can still reach a local
port by pointing its own domain name at 127.0.0.1 (DNS rebinding); such a request carries that name as Host.
"""

LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "[::1]"})
EVERY_ADDRESS = frozenset({"", "0.0.0.0", "::"})


def host_name(header):
    """The name part of a Host header, lower case, without the port."""
    value = (header or "").strip().lower()
    if value.startswith("["):
        return value.partition("]")[0] + "]"
    return value.partition(":")[0]


def host_allowed(header, bind):
    """True for a loopback name or the bound address. Binding to every address is a deliberate exposure that
    cannot be checked by name, so any Host is answered then."""
    if bind in EVERY_ADDRESS:
        return True
    return host_name(header) in LOOPBACK_NAMES | {bind.lower()}
