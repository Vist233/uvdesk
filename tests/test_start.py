"""The program as a user starts it."""

import os
import re
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from uvdesk import jobs

ROOT = Path(__file__).parents[1]


def start(*arguments, command=(sys.executable, "-m", "uvdesk"), **env):
    return subprocess.Popen([*command, *map(str, arguments)], env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")


def address(running):
    return re.search(r"http://\S+", running.stdout.readline())[0]


def end(running):
    if os.name == "nt":  # there uvx does not pass the end on to uvdesk
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(running.pid)], capture_output=True)
    running.terminate()  # not kill: uvx has to pass it on
    running.communicate(timeout=30)


def test_a_used_port_is_told_in_words(tmp_path):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        for port in (other.getsockname()[1], 70000):
            _, words = start(tmp_path, "--no-browser", "--port", port).communicate(timeout=30)
            assert f"cannot use port {port}" in words and "Traceback" not in words


def test_no_uv_is_told_in_words(tmp_path):
    env = {"PATH": str(tmp_path), "UV": ""}
    running = start(tmp_path, "--no-browser", **env)
    _, words = running.communicate(timeout=30)
    assert running.returncode == 1 and "Install it: https://docs.astral.sh/uv" in words


def test_two_at_once(tmp_path):
    first, second = (start(tmp_path, "--no-browser", XDG_CONFIG_HOME=str(tmp_path), APPDATA=str(tmp_path)) for _ in range(2))
    try:
        one, two = address(first), address(second)
        assert one.split("/#")[0] != two.split("/#")[0] and one.split("#")[1] != two.split("#")[1]
    finally:
        end(first)
        end(second)


@pytest.mark.skipif(os.name == "nt", reason="uses a shell script as browser")
def test_answers_while_the_browser_command_still_runs(tmp_path):
    """A browser given in BROWSER can keep the command open until its window is closed."""
    browser = tmp_path / "browser"
    browser.write_text("#!/bin/sh\nsleep 12\n")
    browser.chmod(0o755)
    running = start(tmp_path, BROWSER=str(browser))
    try:
        with urllib.request.urlopen(address(running).split("#")[0], timeout=8) as page:
            assert page.status == 200
    finally:
        end(running)


def test_started_with_uvx_it_leaves_the_cache_alone(tmp_path):
    """uv would wait minutes for the cache that uvdesk itself runs from."""
    from conftest import Client

    running = start("--no-browser", tmp_path, command=(jobs.uv_path(), "tool", "run", "--from", str(ROOT), "uvdesk"),
                    UV_CACHE_DIR=str(tmp_path / "cache"))  # a new cache, so that it is built from the files as they are now
    try:
        client = Client(address(running))
        status, answer = client.call("run", {"action": "cache-prune"})
        assert status == 400 and "uv cache prune" in answer["error"]
    finally:
        end(running)
