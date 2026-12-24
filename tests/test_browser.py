"""The real page in a real browser. Set UVDESK_SHOTS to a folder to keep pictures."""

import os
import re
import subprocess
from pathlib import Path

import pytest

from conftest import slow
from uvdesk import jobs, server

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


@pytest.fixture
def page(client, browser):
    """The start page of `demo`, after everything about it was loaded."""
    page = browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-US").new_page()
    page.problems = []
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    page.on("dialog", lambda d: (page.problems.append("alert"), d.dismiss()))
    page.set_default_timeout(60_000)
    sync_api.expect.set_options(timeout=60_000)
    page.goto(client.address)
    loaded(page)
    yield page
    assert page.problems == []
    page.context.close()


def loaded(page):
    sync_api.expect(page.locator(".switch button", has_text="Outdated")).to_have_text(re.compile(r"Outdated [0-9–]"))


def row(page, name):
    return page.locator("tbody tr", has=page.locator(".name", has_text=name))


def dialog(page, button):
    page.locator("dialog").get_by_role("button", name=button, exact=True).click()


def test_what_was_typed_stays_when_the_page_is_drawn_again(client, page):
    page.locator("#add-name").fill("iniconfig")
    page.locator("form select").select_option("group:dev")
    page.locator(".switch button", has_text="Yours").click()
    assert (page.locator("#add-name").input_value(), page.locator("form select").input_value()) == ("iniconfig", "group:dev")
    page.reload()
    page.locator("#add-name").fill("no-such-package-uvdesk-1")  # before the outdated packages are known
    page.locator("form select").select_option("group:dev")
    loaded(page)
    page.locator("#add-name").press("Enter")
    sync_api.expect(page.locator("#console-command")).to_have_text("$ uv add --group dev no-such-package-uvdesk-1")
    sync_api.expect(page.locator("#console-state")).to_have_text("✕ Failed")
    loaded(page)
    assert (page.locator("#add-name").input_value(), page.locator("form select").input_value()) == ("no-such-package-uvdesk-1", "group:dev")


def test_says_what_sync_would_take_away(client, page):
    subprocess.run([jobs.uv_path(), "pip", "install", "six"], cwd=client.demo, env=jobs.clean_environment(), check=True, capture_output=True)
    page.get_by_role("button", name="Sync", exact=True).click()
    sync_api.expect(page.locator("dialog[open]")).to_contain_text("six")
    dialog(page, "Cancel")
    assert client.app.jobs.jobs == {}
    row(page, "rich").get_by_role("button", name="Remove").click()
    sync_api.expect(page.locator("dialog[open]")).to_contain_text("six")
    page.keyboard.press("Escape")
    assert client.app.jobs.jobs == {}
    page.get_by_role("button", name="Sync", exact=True).click()
    dialog(page, "Continue")
    sync_api.expect(page.locator("#console-output")).to_contain_text("- six==")


def test_one_command_does_not_hide_the_other(client, page, monkeypatch, tmp_path):
    go = slow(monkeypatch, tmp_path)
    page.get_by_role("button", name="Sync", exact=True).click()
    sync_api.expect(page.locator("#console-output")).to_contain_text("started")
    row(page, "rich").get_by_role("button", name="Remove").click()
    sync_api.expect(page.locator("dialog")).to_contain_text("still working")
    dialog(page, "Close")
    sync_api.expect(page.locator("#console-command")).to_have_text("$ uv sync")
    page.locator("#console-close").click()
    page.wait_for_timeout(700)
    assert page.locator("#console").is_hidden()
    go.touch()
    sync_api.expect(page.locator("#console-state")).to_have_text("✓ Done")


def test_the_stop_button(client, page, monkeypatch, tmp_path):
    slow(monkeypatch, tmp_path)
    page.get_by_role("button", name="Sync", exact=True).click()
    sync_api.expect(page.locator("#console-output")).to_contain_text("started")
    page.locator("#console-stop").click()
    sync_api.expect(page.locator("#console-state")).to_have_text("✕ Failed")
    sync_api.expect(page.locator("#console-stop")).to_be_hidden()


def test_limits_with_a_marker_or_far_away_are_left_alone(client, page):
    file = client.demo / "pyproject.toml"
    file.write_text(file.read_text().replace('"requests<2.30"', "\"requests<2.30 ; python_version > '3'\""))
    page.reload()
    loaded(page)
    sync_api.expect(row(page, "requests")).to_contain_text("held back by <2.30")
    assert row(page, "requests").get_by_role("button").all_inner_texts() == ["requests", "Remove"]
    file.write_text(file.read_text().replace("requests<2.30 ; python_version > '3'", "requests>=2,<99"))
    page.reload()
    loaded(page)
    assert "held back" not in row(page, "requests").inner_text()
    assert row(page, "requests").get_by_role("button").all_inner_texts() == ["requests", "Upgrade", "Remove"]


def test_does_not_say_up_to_date_when_it_could_not_look(client, page, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("no network")

    monkeypatch.setattr(server.jobs, "query", broken)
    page.locator("#projects button").click()
    sync_api.expect(page.locator(".card .bad")).to_have_text("no network")
    page.locator(".switch button", has_text="Outdated").click()
    assert page.locator(".switch button", has_text="Outdated").inner_text() == "Outdated –" and "up to date" not in page.locator("main").inner_text()


def test_names_are_text_and_never_html(client, page):
    folder = client.demo.parent / "<b>x"
    try:
        folder.mkdir()
    except OSError:  # Windows allows no such name
        folder = client.demo.parent / "x"
        folder.mkdir()
    evil = "<img src=x onerror=alert(1)>"
    (folder / "pyproject.toml").write_text(f'[project]\nname = "{evil}"\nversion = "{evil}"\ndescription = "{evil}"\ndependencies = ["rich {evil}"]\n')
    page.reload()
    page.locator("#projects button", has_text="onerror").click()
    sync_api.expect(page.locator("h1")).to_have_text(evil)
    page.locator("td .name").click()
    sync_api.expect(page.locator("dialog")).to_contain_text("You added it yourself")
    assert page.locator("main img, dialog img, #projects img").count() == 0


def test_folders_from_none_to_one_and_back(client, page):
    page.get_by_role("button", name="Folders").click()
    dialog(page, "Remove")
    sync_api.expect(page.locator("main")).to_contain_text("No Python projects found here")
    page.locator("dialog input").fill(str(client.demo / "none"))
    page.keyboard.press("Enter")
    sync_api.expect(page.locator("dialog .bad")).to_contain_text("no such folder")
    page.locator("dialog input").fill(str(client.demo))
    page.keyboard.press("Enter")
    sync_api.expect(page.locator("h1")).to_have_text("demo")


def test_a_tool_is_only_uninstalled_after_a_question(client, page):
    page.get_by_role("button", name="Tools").click()
    page.get_by_placeholder("Tool name").fill("ruff==0.9.0")
    page.keyboard.press("Enter")
    page.locator("td", has_text="ruff").first.wait_for()
    page.get_by_role("button", name="Uninstall").click()
    dialog(page, "Cancel")
    assert client.call("tools")[1]
    page.get_by_role("button", name="Uninstall").click()
    dialog(page, "Uninstall")
    sync_api.expect(page.locator("main")).to_contain_text("No tools installed yet")


def test_the_address_of_a_new_start_in_the_old_tab(client, page):
    client.app.token = "new"
    page.goto(client.address.split("#")[0] + "#new")
    loaded(page)
    assert "new" not in page.url and page.locator("h1").inner_text() == "demo"


def test_fits_a_narrow_window(client, page):
    page.set_viewport_size({"width": 600, "height": 700})
    for name in (None, "Tools", "Disk space"):
        if name:
            page.get_by_role("button", name=name).click()
            page.locator("h1", has_text=name).wait_for()
        page.wait_for_function("[document.documentElement, document.querySelector('main')].every((e) => e.scrollWidth <= e.clientWidth)", timeout=10_000)  # the map is drawn again a moment later


def test_says_so_when_uvdesk_was_stopped(client, browser, tmp_path):
    from test_start import address, end, start

    running = start(client.demo.parent, "--no-browser")
    page = browser.new_context(locale="en-US").new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.goto(address(running))
    loaded(page)
    end(running)
    page.get_by_role("button", name="Sync", exact=True).click()
    sync_api.expect(page.locator("#console-output")).to_contain_text("Was it stopped?")
    for name in ("Tools", "中文"):
        page.get_by_role("button", name=name).click()
        sync_api.expect(page.locator("main")).to_contain_text("uvdesk")
    sync_api.expect(page.locator("main")).to_contain_text("没有响应")
    assert problems == []
