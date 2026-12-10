"""Run this on the second PC (any Python 3, nothing to install) to check the gateway from the LAN.

Usage: python3 lan_check.py https://192.168.1.185:8443 [PIN]
Without a PIN it checks only what needs none. The certificate is not verified, so this also works before the local CA
is installed; the result says whether the browser will warn. Nothing is changed on the robot: it only reads.
"""
import json
import ssl
import sys
import time
import urllib.error
import urllib.request


def fetch(opener, url, body=None):
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    started = time.time()
    try:
        with opener.open(request, timeout=8) as reply:
            return reply.status, reply.read(), time.time() - started
    except urllib.error.HTTPError as error:
        return error.code, error.read(), time.time() - started
    except (urllib.error.URLError, OSError) as error:
        return 0, str(error).encode(), time.time() - started


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    base, pin = sys.argv[1].rstrip("/"), (sys.argv[2] if len(sys.argv) > 2 else None)
    loose = ssl.create_default_context()
    loose.check_hostname = False
    loose.verify_mode = ssl.CERT_NONE
    import http.cookiejar
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=loose),
                                         urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    strict = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    code, _, _ = fetch(strict, base + "/")
    print("certificate trusted by this PC:", "yes" if code == 200 else "NO (a browser will warn; install the local CA)")
    code, _, secs = fetch(opener, base + "/")
    print(f"page: {code} in {secs:.2f}s")
    code, _, _ = fetch(opener, base + "/api/status")
    print("status without login:", code, "(expect 401)")
    code, _, _ = fetch(opener, base + "/api/login", {"pin": "000000"})
    print("wrong PIN:", code, "(expect 401)")
    if pin:
        code, _, _ = fetch(opener, base + "/api/login", {"pin": pin})
        print("login:", code)
        code, body, secs = fetch(opener, base + "/api/status")
        status = json.loads(body) if code == 200 else {}
        ready = status.get("robot", {}).get("ready")
        print(f"status: {code} role={status.get('role')} robot ready={ready} ({secs:.2f}s)")
        times = [fetch(opener, base + "/api/status")[2] for _ in range(10)]
        print(f"10 status calls: mean {sum(times) / 10:.3f}s, max {max(times):.3f}s")
    plain = urllib.request.build_opener()
    code, _, _ = fetch(plain, base.replace("https://", "http://").replace(":8443", ":8080") + "/")
    print("plain http port answers:", "yes (should not)" if code else "no (good)")


if __name__ == "__main__":
    main()
