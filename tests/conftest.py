"""A computer of its own for each test run: uv's tools, Pythons and settings go to a temporary folder. The download cache is shared."""

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from uvdesk import jobs, server


class Client:
    def __init__(self, address):
        self.base, self.token = address.split("/#")

    def call(self, name, values=None, token=None, host=None):
        headers = {"X-Token": self.token if token is None else token}
        if host:
            headers["Host"] = host
        data = None if values is None else json.dumps(values).encode()
        request = urllib.request.Request(f"{self.base}/api/{name}", data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=180) as answer:
                return answer.status, json.load(answer)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def finish(self, name, values):
        status, job = self.call(name, values)
        assert status == 200, job
        while job["code"] is None:
            time.sleep(0.1)
            job = self.call(f"job?id={job['id']}")[1]
        return job


def slow(monkeypatch, tmp_path):
    """Replaces `uv sync` by a program that waits until the returned file exists."""
    go = tmp_path / "go"
    real = subprocess.Popen
    code = f"import os,time\nprint('started', flush=True)\nwhile not os.path.exists({str(go)!r}): time.sleep(0.05)"

    class Popen(real):
        def __init__(self, arguments, *rest, **more):
            super().__init__([sys.executable, "-c", code] if "sync" in arguments else arguments, *rest, **more)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    return go


@pytest.fixture(scope="session")
def computer(tmp_path_factory):
    root = tmp_path_factory.mktemp("computer")
    patch = pytest.MonkeyPatch()
    for name in ("UV_TOOL_DIR", "UV_TOOL_BIN_DIR", "UV_PYTHON_INSTALL_DIR", "UV_PYTHON_BIN_DIR"):
        patch.setenv(name, str(root / name.lower()))
    yield root
    patch.undo()


@pytest.fixture
def client(computer, tmp_path):
    code = tmp_path / "code"
    demo = code / "demo"
    demo.mkdir(parents=True)
    env = jobs.clean_environment()
    for arguments in (["init", "--bare", "--name", "demo"], ["add", "requests<2.30", "rich"], ["add", "--dev", "iniconfig"]):
        subprocess.run([jobs.uv_path(), *arguments], cwd=demo, env=env, check=True, capture_output=True)
    running, address = server.create([str(code)], tmp_path / "config" / "config.json")
    threading.Thread(target=running.serve_forever, daemon=True).start()
    client = Client(address)
    client.address, client.demo, client.app = address, demo, running.RequestHandlerClass.app
    assert client.call("projects")[0] == 200
    yield client
    running.shutdown()
