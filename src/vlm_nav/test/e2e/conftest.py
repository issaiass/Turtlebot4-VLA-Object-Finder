"""Fixtures of the browser tests (plan epic 39): the real gateway on a mock robot, driven by Chromium.

One command runs them: PYTHONPATH=src/vlm_nav python -m pytest src/vlm_nav/test/e2e. They skip when Playwright or a
Chromium binary is missing (CHROMIUM names a binary), so the plain unit run is not affected. On a failure the test
keeps a screenshot and a Playwright trace in artifacts/e2e/<test name>/ (open the trace with
`python -m playwright show-trace`). The folder is git-ignored.
"""
import os
import re

import pytest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    # Leave these files out. A pytest.skip here would skip the whole unit run on older pytest versions.
    if os.environ.get("E2E_REQUIRED"):
        raise
    collect_ignore_glob = ["test_e2e_*.py"]
else:
    from e2e_support import FAILURES, PAGE_TIMEOUT_MS, Gateway, _chromium


@pytest.fixture
def gateway(tmp_path):
    """Make a gateway: gateway(**create_app options) -> Gateway. All of them stop at the end of the test."""
    made = []

    def make(**options):
        made.append(Gateway(tmp_path, **options))
        return made[-1]

    yield make
    for each in made:
        each.stop()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        binary = _chromium(playwright)
        instance = playwright.chromium.launch(
            executable_path=binary, args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        yield instance
        instance.close()


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    setattr(item, "report_" + call.when, outcome.get_result())


@pytest.fixture
def new_page(browser, request):
    """Make a page: new_page(width=390, height=900) -> Page. A failed test keeps a screenshot and a trace."""
    contexts = []

    def make(width=390, height=900, **options):
        context = browser.new_context(viewport={"width": width, "height": height}, **options)
        context.set_default_timeout(PAGE_TIMEOUT_MS)
        context.tracing.start(screenshots=True, snapshots=True)
        page = context.new_page()
        contexts.append((context, page))
        return page

    yield make
    report = vars(request.node).get("report_call")
    failed = report is not None and report.failed
    folder = FAILURES / re.sub(r"[^\w.-]+", "_", request.node.name)
    for index, (context, page) in enumerate(contexts):
        if failed:
            folder.mkdir(parents=True, exist_ok=True)
            if not page.is_closed():
                page.screenshot(path=str(folder / f"page{index}.png"))
            context.tracing.stop(path=str(folder / f"trace{index}.zip"))
        else:
            context.tracing.stop()
        context.close()
