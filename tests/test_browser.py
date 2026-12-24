"""The real page in a real browser. Set UVDESK_SHOTS to a folder to keep pictures."""

import os
import re
import subprocess
import threading
import time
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


def until(true, seconds=30):
    end = time.time() + seconds
    while not true():
        assert time.time() < end, "waited too long"
        time.sleep(0.1)


def finished(page, command, state="✓ Done"):
    sync_api.expect(page.locator("#console-command")).to_have_text(f"$ {command}")
    sync_api.expect(page.locator("#console-state")).to_have_text(state)


def project(client, page, name, text):
    """A project next to `demo`, opened in the page."""
    folder = client.demo.parent / name
    folder.mkdir()
    (folder / "pyproject.toml").write_text(text, encoding="utf-8")
    page.reload()
    page.locator(f"#projects button[title$='{name}']").click()
    return folder


def minimal(name, more=""):
    return f'[project]\nname = "{name}"\nversion = "1"\nrequires-python = ">=3.11"\n{more}'


def files(folder):
    return [(folder / name).read_bytes() for name in ("pyproject.toml", "uv.lock")]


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
    sync_api.expect(page).to_have_url(client.base + "/")  # the page loads itself again
    loaded(page)
    assert page.locator("h1").inner_text() == "demo"


def test_fits_a_narrow_window(client, page):
    page.set_viewport_size({"width": 600, "height": 700})
    for name in (None, "Tools", "Disk space"):
        if name:
            page.get_by_role("button", name=name).click()
            page.locator("h1", has_text=name).wait_for()
        fits = "[document.documentElement, document.querySelector('main')].every((e) => e.scrollWidth <= e.clientWidth)"
        until(lambda: page.evaluate(fits))  # the map is drawn again a moment later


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


def test_adds_with_extras_and_a_limit_to_a_group(client, page):
    page.locator("#add-name").fill("httpx[http2]>=0.27,<1 sniffio")
    page.locator("form select").select_option("group:dev")
    page.get_by_role("button", name="Add", exact=True).click()
    finished(page, "uv add --group dev 'httpx[http2]>=0.27,<1' sniffio")
    sync_api.expect(row(page, "httpx")).to_contain_text("group dev")
    sync_api.expect(row(page, "h2")).to_be_visible()
    sync_api.expect(page.locator("#add-name")).to_have_value("")
    assert "httpx[http2]>=0.27,<1" in (client.demo / "pyproject.toml").read_text().split("[dependency-groups]")[1]


def test_a_wrong_name_changes_nothing(client, page):
    before = files(client.demo)
    for wrong in ("../x", "--index-url=https://example.org", "rich;", "https://example.org/x.whl"):
        page.locator("#add-name").fill(wrong)
        page.locator("#add-name").press("Enter")
        sync_api.expect(page.locator("#console-output")).to_contain_text(f"not a valid package: '{wrong}'")
    assert files(client.demo) == before and client.app.jobs.jobs == {}


def test_removes_from_the_right_group(client, page):
    file = client.demo / "pyproject.toml"
    file.write_text(file.read_text().replace('dependencies = [', 'dependencies = [\n    "iniconfig",', 1))
    page.reload()
    loaded(page)
    page.locator("tbody tr", has_text="iniconfig").filter(has_text="group dev").get_by_role("button", name="Remove").click()
    finished(page, "uv remove --group dev iniconfig")
    sync_api.expect(page.locator("tbody tr", has_text="iniconfig")).to_have_count(1)
    assert '"iniconfig",' in file.read_text()


def old_lock(client, page, name):
    """A project whose limit allows more than its uv.lock has."""
    folder = project(client, page, name, minimal(name, 'dependencies = ["idna==3.1", "six==1.15.0"]\n'))
    for arguments in (["sync"], ["lock"]):
        subprocess.run([jobs.uv_path(), *arguments], cwd=folder, env=jobs.clean_environment(), check=True, capture_output=True)
        file = folder / "pyproject.toml"
        file.write_text(file.read_text().replace("==", ">="))
    page.reload()
    page.locator(f"#projects button[title$='{name}']").click()
    sync_api.expect(page.locator("h1")).to_have_text(name)
    sync_api.expect(row(page, "idna")).to_contain_text("3.1 →")
    return folder


def test_upgrades_only_the_package_that_was_clicked(client, page):
    old_lock(client, page, "old")
    row(page, "idna").get_by_role("button", name="Upgrade").click()
    finished(page, "uv sync --upgrade-package idna")
    sync_api.expect(row(page, "idna")).not_to_contain_text("→")
    sync_api.expect(row(page, "six")).to_contain_text("1.15.0 →")


def test_upgrades_all_and_takes_it_back(client, page):
    folder = old_lock(client, page, "old")
    before = files(folder)
    page.get_by_role("button", name="Upgrade all").click()
    finished(page, "uv sync --upgrade")
    sync_api.expect(page.locator(".switch button", has_text="Outdated")).to_have_text("Outdated 0")
    assert files(folder) != before
    page.locator("#console-undo").click()
    finished(page, "uv sync --frozen")
    sync_api.expect(row(page, "idna")).to_contain_text("3.1 →")
    assert files(folder) == before


def test_uses_another_version(client, page):
    page.locator("td .name", has_text="requests").click()
    page.locator("dialog select").select_option("2.28.2")
    dialog(page, "Use this version")
    finished(page, "uv add requests==2.28.2")
    sync_api.expect(row(page, "requests")).to_contain_text("==2.28.2")
    assert "requests==2.28.2" in (client.demo / "pyproject.toml").read_text()


def test_undo_does_not_lose_what_the_user_wrote_since(client, page):
    row(page, "rich").get_by_role("button", name="Remove").click()
    finished(page, "uv remove rich")
    file = client.demo / "pyproject.toml"
    file.write_text(file.read_text() + "\n# mine\n")
    page.locator("#console-undo").click()
    sync_api.expect(page.locator("#console-output")).to_contain_text("undo would lose those changes")
    assert "# mine" in file.read_text() and "rich" not in file.read_text()


def test_the_first_sync_makes_a_lock_and_undo_takes_it_away(client, page):
    folder = project(client, page, "fresh", minimal("fresh", 'dependencies = ["six"]\n'))
    sync_api.expect(page.locator("main")).to_contain_text("no uv.lock yet")
    sync_api.expect(page.get_by_role("button", name="Security check")).to_be_disabled()
    page.get_by_role("button", name="Sync", exact=True).click()
    sync_api.expect(page.locator("#console-undo")).to_be_visible()
    sync_api.expect(page.get_by_role("button", name="Security check")).to_be_enabled()
    page.locator("#console-undo").click()
    sync_api.expect(page.locator("main")).to_contain_text("no uv.lock yet")
    assert not (folder / "uv.lock").exists()


def test_a_deleted_environment_comes_back_with_sync(client, page):
    before = files(client.demo)
    page.get_by_role("button", name="Disk space").click()
    page.get_by_role("button", name="Delete").click()
    sync_api.expect(page.locator("dialog[open]")).to_contain_text("Sync brings it back")
    dialog(page, "Cancel")
    assert (client.demo / ".venv" / "pyvenv.cfg").exists()
    page.get_by_role("button", name="Delete").click()
    dialog(page, "Delete")
    sync_api.expect(page.locator("main")).to_contain_text("Nothing to show")
    assert not (client.demo / ".venv").exists()
    page.locator("#projects button").click()
    sync_api.expect(page.locator(".facts")).to_contain_text("no environment")
    page.get_by_role("button", name="Sync", exact=True).click()
    finished(page, "uv sync")
    sync_api.expect(page.locator(".facts")).to_contain_text("Python 3")
    assert files(client.demo) == before


def test_a_broken_project_says_why_and_the_others_still_work(client, page):
    project(client, page, "broken", "[project\n")
    sync_api.expect(page.locator(".card .bad")).to_contain_text("line 1")
    assert page.get_by_role("button", name="Sync", exact=True).count() == page.locator("#add-name").count() == 0
    page.locator("#projects button", has_text="demo").click()
    sync_api.expect(row(page, "requests")).to_be_visible()


def test_a_folder_with_only_an_environment_cannot_be_changed(client, page):
    folder = client.demo.parent / "bare"
    folder.mkdir()
    for arguments in (["venv"], ["pip", "install", "six"]):
        subprocess.run([jobs.uv_path(), *arguments], cwd=folder, env=jobs.clean_environment(), check=True, capture_output=True)
    (folder / "pyproject.toml").write_text('[dependency-groups]\ndev = ["six"]\n')  # but no project
    page.reload()
    page.locator("#projects button", has_text="bare").click()
    sync_api.expect(page.locator("main")).to_contain_text("packages are only shown")
    sync_api.expect(row(page, "six")).to_be_visible()
    assert page.locator("main").get_by_role("button", name=re.compile("^(Sync|Remove|Upgrade|Add)$")).count() == 0


def test_a_workspace_member_can_be_changed(client, page):
    root = project(client, page, "space", minimal("root", '[tool.uv.workspace]\nmembers = ["one"]\n'))
    (root / "one").mkdir()
    (root / "one" / "pyproject.toml").write_text(minimal("one"))
    page.reload()
    page.locator("#projects button[title$='one']").click()
    page.locator("#add-name").fill("six")
    page.locator("#add-name").press("Enter")
    finished(page, "uv add six")
    sync_api.expect(row(page, "six")).to_be_visible()
    assert page.get_by_text("no uv.lock yet").count() == 0 and not (root / "one" / "uv.lock").exists()
    assert "six" in (root / "one" / "pyproject.toml").read_text() and "six" not in (root / "pyproject.toml").read_text()


def test_works_in_a_folder_with_spaces_and_other_letters(client, page):
    folder = project(client, page, "my project 项目 é", minimal("spaced"))
    page.locator("#add-name").fill("six")
    page.locator("#add-name").press("Enter")
    finished(page, "uv add six")
    sync_api.expect(row(page, "six")).to_be_visible()
    assert "six" in (folder / "pyproject.toml").read_text(encoding="utf-8")


def test_finds_a_project_with_the_keyboard_only(client, page):
    project(client, page, "other", minimal("other"))
    page.locator("#filter").focus()
    page.keyboard.type("OTH")
    sync_api.expect(page.locator("#projects button")).to_have_count(1)
    page.locator("#filter").fill("dem")
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    sync_api.expect(page.locator("h1")).to_have_text("demo")
    page.locator("#filter").fill("")
    sync_api.expect(page.locator("#projects button")).to_have_count(2)


def test_language_and_colours_are_remembered(client, page):
    page.get_by_role("button", name="中文").click()
    sync_api.expect(page.get_by_role("button", name="同步", exact=True)).to_be_visible()
    was = page.locator("html").get_attribute("data-theme")
    page.locator("#theme").click()
    page.reload()
    sync_api.expect(page.get_by_role("button", name="同步", exact=True)).to_be_visible()
    assert page.locator("html").get_attribute("lang") == "zh" and page.locator("html").get_attribute("data-theme") != was


def test_without_the_token_nothing_is_shown(client, browser):
    page = browser.new_context(locale="en-US").new_page()
    page.goto(client.base)
    sync_api.expect(page.locator("main")).to_contain_text("open uvdesk with the address printed in the terminal")
    assert "demo" not in page.locator("body").inner_text()
    page.context.close()


def hold(monkeypatch, name):
    """Lets the page wait for the details of one project until the returned event is set."""
    go, real = threading.Event(), server.GET["project"]

    def details(app, values):
        if Path(values["path"]).name == name:
            go.wait(60)
        return real(app, values)

    monkeypatch.setitem(server.GET, "project", details)
    return go


def test_a_late_answer_does_not_show_another_project(client, page, monkeypatch):
    """Its buttons would change the wrong project."""
    project(client, page, "other", minimal("other"))
    go = hold(monkeypatch, "demo")
    page.locator("#projects button", has_text="demo").click()
    page.locator("#projects button", has_text="other").click()
    sync_api.expect(page.locator("h1")).to_have_text("other")
    with page.expect_response(lambda r: "/api/project?" in r.url and "demo" in r.url):
        go.set()
    page.wait_for_timeout(300)
    page.locator(".switch button", has_text="Yours").click()  # draws the page again
    assert page.locator("h1").inner_text() == "other" and row(page, "requests").count() == 0


def test_the_last_project_cannot_be_changed_while_the_next_one_loads(client, page, monkeypatch):
    project(client, page, "other", minimal("other"))
    page.locator("#projects button", has_text="demo").click()
    sync_api.expect(row(page, "requests")).to_be_visible()
    go = hold(monkeypatch, "other")
    page.locator("#projects button", has_text="other").click()
    page.wait_for_timeout(300)
    left = page.locator("main button, main input").count()
    go.set()
    sync_api.expect(page.locator("h1")).to_have_text("other")
    assert left == 0
