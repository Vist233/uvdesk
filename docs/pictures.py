"""Makes the pictures of the README: builds five example projects and photographs the interface.
Usage: uv run python docs/pictures.py WORK_FOLDER"""

import shutil
import subprocess
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from uvdesk import jobs, server

PROJECTS = {
    "photo-search": ["opencv-python-headless", "pillow<11", "onnxruntime", "scikit-learn", "fastapi<0.110", "uvicorn"],
    "sales-report": ["pandas<3", "polars", "matplotlib", "jupyterlab"],
    "price-watcher": ["requests<2.30", "beautifulsoup4", "rich"],
    "team-bot": ["discord.py", "aiosqlite"],
    "blog-api": ["django<5", "psycopg[binary]", "gunicorn<22"],
}


def uv(folder, *arguments):
    subprocess.run([jobs.uv_path(), *arguments], cwd=folder, env=jobs.clean_environment(), check=True, capture_output=True)


def main():
    work = Path(sys.argv[1]).resolve()
    code, out = work / "code", Path(__file__).parent
    for name, packages in PROJECTS.items():
        folder = code / name
        if not (folder / "uv.lock").exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            uv(folder, "init", "--bare", "--name", name, "--python", "3.12")
            uv(folder, "add", *packages)
            uv(folder, "add", "--dev", "pytest", "ruff")
    running, address = server.create([str(code)], work / "config.json")
    threading.Thread(target=running.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for language, theme in (("en", "dark"), ("zh", "light")):
            page = browser.new_context(viewport={"width": 1360, "height": 880}, device_scale_factor=1.5).new_page()
            page.set_default_timeout(90_000)
            page.add_init_script(f"localStorage.language = '{language}'; localStorage.theme = '{theme}'")
            page.goto(address)
            page.locator("#projects button", has_text="photo-search").click()
            page.locator("td .new").first.wait_for()
            page.get_by_role("button", name="Security check" if language == "en" else "安全检查").click()
            page.locator(".facts .bad").wait_for()
            page.screenshot(path=out / f"project-{language}.png")
            page.locator("nav button").nth(2).click()
            page.locator(".bar").first.wait_for()
            page.screenshot(path=out / f"disk-{language}.png")
        browser.close()
    running.shutdown()


if __name__ == "__main__":
    main()
