"""The real page in a real browser. Set UVDESK_SHOTS to a folder to keep pictures."""

import os
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="session")
def browser():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


def shot(page, name):
    if os.environ.get("UVDESK_SHOTS"):
        page.screenshot(path=Path(os.environ["UVDESK_SHOTS"]) / f"{name}.png")


def test_the_whole_way(client, browser):
    page = browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-US", color_scheme="light").new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.goto(client.address)
    expect = sync_api.expect
    page.set_default_timeout(60_000)
    expect.set_options(timeout=60_000)

    expect(page.locator("h1")).to_have_text("demo")
    expect(page.locator("tr", has_text="requests").get_by_text("held back by <2.30")).to_be_visible()
    assert client.token not in page.url
    page.get_by_role("button", name="Security check").click()
    expect(page.locator(".facts .bad")).to_contain_text("known vulnerabilities")
    shot(page, "holes")

    page.locator("tr", has_text="requests").get_by_role("button", name="Raise limit").click()
    expect(page.locator("#console-state")).to_have_text("✓ Done")
    expect(page.locator("#console-command")).to_contain_text("uv add 'requests>=")
    expect(page.locator("tr", has_text="requests").get_by_text("held back")).to_have_count(0)
    page.locator("#console-undo").click()
    expect(page.locator("tr", has_text="requests").get_by_text("held back by <2.30")).to_be_visible()

    page.locator("#add-name").fill("httpx")
    expect(page.locator(".found")).to_contain_text("HTTP client")
    page.locator("#add-name").press("Enter")
    expect(page.locator("#console-state")).to_have_text("✓ Done")
    expect(page.locator("td .name", has_text="httpcore")).to_be_visible()
    page.locator("td .name", has_text="httpcore").click()
    expect(page.locator("dialog")).to_contain_text("httpx → httpcore")
    page.locator("dialog").get_by_role("button", name="Close").click()
    expect(page.locator("#map div").nth(5)).to_be_visible()
    shot(page, "project")

    page.get_by_role("button", name="Disk space").click()
    page.locator("tr", has_text="demo").get_by_role("button", name="Delete").click()
    page.locator("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator("tr", has_text="demo")).to_have_count(0)
    assert not (client.demo / ".venv").exists()
    page.get_by_role("button", name="Python versions").click()
    expect(page.locator("h2", has_text="Available")).to_be_visible()
    page.get_by_role("button", name="中文").click()
    expect(page.locator("h1")).to_have_text("Python 版本")
    shot(page, "pythons-zh")
    assert problems == []
