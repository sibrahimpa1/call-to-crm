"""The demo page in a real browser. Skipped where Playwright isn't installed: pip install playwright && playwright install chromium.
CHROME=/path/to/chrome uses a browser that is already there."""
import os
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
PAGE = Path(os.environ.get("PAGE") or Path(__file__).parent.parent / "site" / "index.html").resolve().as_uri()


@pytest.fixture(scope="module")
def chrome():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROME"))
        yield b
        b.close()


@pytest.fixture
def page(chrome):
    pg = chrome.new_page(viewport={"width": 1400, "height": 900})
    pg.set_default_timeout(4000)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    yield pg
    pg.close()
    assert not errors


def item(pg, call, label):
    return f'[data-item="{pg.locator(f".dec li.item:has(h3:text-is({label!r}))").first.get_attribute("data-item")}"]'


def test_a_reload_keeps_the_review_and_start_over_clears_it(page):
    page.goto(PAGE + "#call/C-102")
    page.click('[data-act="accept-clean"]')
    page.reload()
    assert "9 of 11" in page.inner_text(".foot")
    page.click("#reset")
    assert "0 of 11" in page.inner_text(".foot")
    page.click('#toast [data-act="toast-undo"]')
    assert "9 of 11" in page.inner_text(".foot")


def test_typing_survives_a_sync_on_another_call(page):
    page.goto(PAGE + "#call/C-102")
    page.click('[data-act="accept-clean"]')
    page.click('[data-act="keep-crm"]')
    page.click(item(page, "C-102", "Email") + ' [data-act="reject"]')
    page.click('[data-act="sync"]')
    assert not page.is_visible('#toast [data-act="toast-undo"]')         # an undo from before can't reach past the sync
    page.evaluate("location.hash = '#call/C-104'")
    page.click(item(page, "C-104", "Amount") + ' [data-act="edit"]')
    page.fill("#ed", "13500")
    page.wait_for_timeout(1200)
    assert page.input_value("#ed") == "13500"


def test_the_page_refuses_what_the_service_refuses(page):
    page.goto(PAGE + "#call/C-104")
    amount = item(page, "C-104", "Amount")
    page.click(amount + ' [data-act="edit"]')
    page.fill("#ed", "0")
    page.evaluate("document.querySelector('form.edit').noValidate = true")
    page.click("form.edit .primary")
    assert page.input_value("#ed") == "0"
    page.click('[data-act="cancel"]')
    page.click(item(page, "C-104", "Email") + ' [data-act="edit"]')
    page.fill("#ed-body", "   ")
    page.click("form.edit .primary")
    assert page.is_visible("#ed-body")


def test_the_brief_leads_to_the_line_behind_it(page):
    page.goto(PAGE + "#deals/D-202")
    page.click("text=Prep the next call")
    assert "hold the 2026 rate" in page.inner_text(".opener h2")
    page.click('[data-act="brief-copy"]')
    page.locator("#toast", has_text="Cop").wait_for()
    page.click(".opener .btn")
    assert "2026 rate" in page.inner_text(".lines .now")
