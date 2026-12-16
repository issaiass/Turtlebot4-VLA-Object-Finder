"""Plan 39-T.2: sign in, wrong PIN, rate limit, expired session and sign out in the real page."""
from e2e_support import PIN, REVIEWER_PIN, sign_in


def toast_text(page):
    """The text of the newest toast; waits for one to show."""
    page.wait_for_selector("#toasts .toast")
    return page.locator("#toasts .toast").last.inner_text()


def test_right_pin_shows_the_app_and_hides_the_login(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url)
    assert page.is_hidden("#login")
    assert page.is_visible("#logout")
    assert page.inner_text("#pill") == "connected"
    assert "operator" in page.inner_text("#sb-role")


def test_wrong_pin_is_refused_and_the_login_stays(gateway, new_page):
    page = new_page()
    page.goto(gateway().url)
    page.fill("#pin", "000000")
    page.click("#login-form button")
    assert "Wrong PIN" in toast_text(page)
    assert page.is_visible("#login")
    assert page.is_hidden("#app")
    assert page.input_value("#pin") == "000000"  # kept, so a typing slip can be fixed


def test_the_sixth_attempt_in_a_minute_is_rate_limited(gateway, new_page):
    page = new_page()
    page.goto(gateway().url)
    for _ in range(5):
        page.fill("#pin", "000000")
        page.click("#login-form button")
        page.wait_for_function("document.querySelectorAll('#toasts .toast').length > 0")
        page.evaluate("document.getElementById('toasts').innerHTML = ''")
    page.fill("#pin", PIN)  # even the right PIN is refused while locked out
    page.click("#login-form button")
    assert "Wrong PIN" not in toast_text(page)
    assert page.is_hidden("#app")


def test_a_reviewer_pin_signs_in_as_reviewer(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url, pin=REVIEWER_PIN)
    assert "reviewer" in page.inner_text("#sb-role")


def test_an_expired_session_is_refused_and_signing_in_again_works(gateway, new_page):
    """The page keeps showing the app after the server forgot the login (a known gap, see docs/plan.md, 39-T.2).

    What it does today: the next action is refused with a toast, nothing is created, and Log out then the PIN works.
    """
    server = gateway()
    page = new_page()
    sign_in(page, server.url)
    server.forget_sessions()
    page.fill("#text", "check aisle A")
    page.click("#compose button[type=submit]")
    assert "Log in with your PIN" in toast_text(page)
    assert page.is_hidden("#route-card")  # no mission was made
    page.click("#logout")
    page.wait_for_selector("#login:not([hidden])")
    sign_in(page, server.url)
    assert page.is_visible("#app")


def test_log_out_returns_to_the_login_and_the_session_is_gone(gateway, new_page):
    server = gateway()
    page = new_page()
    sign_in(page, server.url)
    page.click("#logout")
    page.wait_for_selector("#login:not([hidden])")
    assert page.is_hidden("#app")
    assert page.evaluate("fetch('/api/settings').then(r => r.status)") == 401
