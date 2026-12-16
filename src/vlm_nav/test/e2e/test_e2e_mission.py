"""Plan 39-T.3: a mission through the real page: type a task, check the plan, approve, run, read the report preview."""
from e2e_support import sign_in


def state_is(page, word, timeout=20000):
    page.wait_for_function(
        "word => document.getElementById('mission-state').textContent.includes(word)", arg=word, timeout=timeout)


def plan_a_mission(page, url, text="check aisle A and the dock"):
    sign_in(page, url)
    page.fill("#text", text)
    page.click("#compose button[type=submit]")
    page.wait_for_selector("#route-card:not([hidden])")


def test_the_plan_shows_the_stops_in_order_before_anything_moves(gateway, new_page):
    page = new_page()
    plan_a_mission(page, gateway().url)
    stops = page.locator("#stops li").all_inner_texts()
    assert len(stops) == 2
    assert "aisle A" in stops[0] and "dock" in stops[1]
    assert page.is_disabled("#run")  # a plan is not run until it is approved
    assert page.is_enabled("#approve")


def test_approve_run_done_then_the_report_preview_opens(gateway, new_page):
    page = new_page()
    server = gateway()
    plan_a_mission(page, server.url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    state_is(page, "done")
    page.goto(server.url + "#reports")
    page.wait_for_selector("#preview:not([hidden]), #send:not([hidden])")
    assert page.inner_text("#pv-stops").strip() == "2"
    assert ".pdf" in page.inner_text("#pv-file")
    assert len(page.inner_text("#pv-hash").strip()) == 64
    assert "/report.pdf" in page.get_attribute("#pv-open", "href")


def test_the_pdf_behind_the_preview_is_a_pdf(gateway, new_page):
    page = new_page()
    server = gateway()
    plan_a_mission(page, server.url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    state_is(page, "done")
    page.goto(server.url + "#reports")
    page.wait_for_selector("#send:not([hidden])")
    head = page.evaluate("fetch(document.getElementById('pv-open').href).then(r => r.text()).then(t => t.slice(0, 5))")
    assert head == "%PDF-"


def test_deny_stops_the_plan_and_end_mission_closes_it(gateway, new_page):
    page = new_page()
    plan_a_mission(page, gateway().url)
    page.click("#deny")
    state_is(page, "paused")
    assert page.is_visible("#resume") and page.is_visible("#end")
    assert page.is_disabled("#run")
    page.click("#end")
    state_is(page, "cancelled")
    assert page.is_hidden("#end")
    assert page.is_disabled("#stop")


def test_a_second_mission_can_be_made_after_the_first_is_closed(gateway, new_page):
    page = new_page()
    plan_a_mission(page, gateway().url)
    page.click("#deny")
    state_is(page, "paused")
    page.click("#end")
    state_is(page, "cancelled")
    page.fill("#text", "check the dock")
    page.click("#compose button[type=submit]")
    page.wait_for_function("document.querySelectorAll('#stops li').length > 0")
    state_is(page, "approving")
