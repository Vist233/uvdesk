import http.client
import json
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import slow
from uvdesk import jobs, server


def project(client):
    return client.call(f"project?path={quote(str(client.demo))}")[1]


def names(client):
    return {p["name"] for p in project(client)["packages"]}


def test_shows_the_project(client):
    projects = client.call("projects")[1]
    assert [(p["name"], p["direct"], p["locked"], p["environment"]) for p in projects] == [("demo", 3, True, True)]
    d = project(client)
    assert {p["name"] for p in d["packages"]} >= {"requests", "urllib3", "rich", "iniconfig"}
    assert all(p["size"] > 1000 and p["installed"] == p["version"] for p in d["packages"])
    assert [x["where"] for x in d["dependencies"]] == ["", "", "group:dev"]


def test_finds_newer_versions_and_holes(client):
    path = quote(str(client.demo))
    before = (client.demo / "uv.lock").read_bytes()
    status, newer = client.call(f"outdated?path={path}")
    assert status == 200 and "requests" in newer and "urllib3" in newer and "rich" not in newer
    status, holes = client.call(f"audit?path={path}")
    assert status == 200 and "requests" in {h["name"] for h in holes}
    assert (client.demo / "uv.lock").read_bytes() == before


def test_add_remove_and_undo(client):
    path = str(client.demo)
    files = [client.demo / "pyproject.toml", client.demo / "uv.lock"]
    before = [f.read_bytes() for f in files]
    job = client.finish("run", {"action": "add", "path": path, "packages": ["iniconfig", "tomli"]})
    assert job["code"] == 0 and job["undo"] and job["command"] == "uv add iniconfig tomli"
    assert "tomli" in names(client)
    undone = client.finish("undo", {"id": job["id"]})
    assert undone["code"] == 0 and [f.read_bytes() for f in files] == before and "tomli" not in names(client)
    assert client.call("undo", {"id": job["id"]})[0] == 400
    job = client.finish("run", {"action": "remove", "path": path, "name": "rich"})
    assert job["code"] == 0 and "rich" not in names(client)
    files[0].write_text(files[0].read_text() + "\n# mine\n")
    status, answer = client.call("undo", {"id": job["id"]})
    assert status == 400 and "changed after" in answer["error"] and "# mine" in files[0].read_text()


def test_shows_the_words_of_uv_when_it_fails(client):
    job = client.finish("run", {"action": "add", "path": str(client.demo), "packages": ["no-such-package-uvdesk-1"]})
    assert job["code"] != 0 and "no-such-package-uvdesk-1" in job["output"] and not job["undo"]


def test_deletes_only_environments_of_listed_projects(client, tmp_path):
    other = tmp_path / "other"
    (other / ".venv").mkdir(parents=True)
    (other / ".venv" / "pyvenv.cfg").touch()
    for path in (other, client.demo / ".." / ".." / "other", tmp_path):
        assert client.call("delete-environment", {"path": str(path)})[0] == 400
    assert (other / ".venv" / "pyvenv.cfg").exists()
    assert client.call("disk")[1]["environments"][0]["size"] > 100_000
    assert client.call("delete-environment", {"path": str(client.demo)})[0] == 200
    assert not (client.demo / ".venv").exists() and (client.demo / "uv.lock").exists()
    assert client.finish("run", {"action": "sync", "path": str(client.demo)})["code"] == 0 and "rich" in names(client)


def test_tools(client):
    assert client.finish("run", {"action": "tool-install", "name": "ruff==0.9.0"})["code"] == 0
    tool = client.call("tools")[1][0]
    assert (tool["name"], tool["version"], tool["commands"]) == ("ruff", "0.9.0", ["ruff"]) and tool["latest"]
    assert client.finish("run", {"action": "tool-uninstall", "name": "ruff"})["code"] == 0
    assert client.call("tools")[1] == []


def test_pythons(client):
    answer = client.call("pythons")[1]
    assert answer["installed"] and any(p["version"].startswith("3.14") for p in answer["available"] + answer["installed"])


def test_strangers_get_nothing(client):
    assert client.call("projects", token="wrong")[0] == 403
    assert client.call("projects", host="evil.example")[0] == 403
    assert client.call("run", {"action": "sync", "path": str(client.demo)}, token="")[0] == 403
    assert client.call("run", {"action": "sync", "path": "/"})[0] == 400


def test_folders_are_remembered(client, tmp_path):
    more = tmp_path / "more"
    more.mkdir()
    assert client.call("add-folder", {"folder": str(more)})[1][-1] == str(more.resolve())
    assert str(more.resolve()) in json.loads((tmp_path / "config" / "config.json").read_text())["folders"]
    assert client.call("add-folder", {"folder": str(tmp_path / "none")})[0] == 400


def add_project(client, name, text):
    """A project next to `demo`, without the help of uv."""
    folder = client.demo.parent / name
    folder.mkdir(parents=True)
    (folder / "pyproject.toml").write_text(text)
    client.call("projects")
    return folder


def minimal(name, more=""):
    return f'[project]\nname = "{name}"\nversion = "1"\nrequires-python = ">=3.11"\n{more}'


def test_a_wide_limit_does_not_hold_a_version_back(client):
    file = client.demo / "pyproject.toml"
    file.write_text(file.read_text().replace("requests<2.30", "requests>=2,<99"))
    newer = client.call(f"outdated?path={quote(str(client.demo))}")[1]["requests"]
    assert newer["latest"].startswith("2.") and newer["held"] == []
    file.write_text(file.read_text().replace("requests>=2,<99", "requests<2.30"))
    assert client.call(f"outdated?path={quote(str(client.demo))}")[1]["requests"]["held"] == ["<2.30"]


def test_counts_a_hole_once(client, monkeypatch):
    hole = {"dependency": {"name": "Requests"}, "summary": "x", "fix_versions": ["2"]}
    report = {"vulnerabilities": [{**hole, "id": "GHSA-1", "aliases": ["CVE-1", "PYSEC-1"]}, {**hole, "id": "PYSEC-1", "aliases": ["CVE-1", "GHSA-1"]},
                                  {**hole, "id": "GHSA-2", "aliases": []}, {**hole, "id": "GHSA-1", "aliases": None, "dependency": {"name": "other"}}]}
    monkeypatch.setattr(jobs, "query", lambda *_, **__: json.dumps(report))
    holes = client.call(f"audit?path={quote(str(client.demo))}")[1]
    assert [(h["name"], h["id"]) for h in holes] == [("requests", "GHSA-1"), ("requests", "GHSA-2"), ("other", "GHSA-1")]


def test_finds_newer_versions_in_every_group(client):
    assert client.finish("run", {"action": "add", "path": str(client.demo), "where": "group:docs", "packages": ["idna<3"]})["code"] == 0
    assert "idna" in client.call(f"outdated?path={quote(str(client.demo))}")[1]
    folder = add_project(client, "groups", minimal("groups", '[dependency-groups]\ndocs = ["six==1.16.0"]\n'))
    assert client.finish("run", {"action": "sync", "path": str(folder)})["code"] == 0
    assert client.call(f"outdated?path={quote(str(folder))}")[1]["six"]["held"] == ["==1.16.0"]


def test_a_workspace_member_uses_the_lock_of_the_workspace(client):
    root = add_project(client, "space", minimal("root", '[tool.uv.workspace]\nmembers = ["packages/*"]\n'))
    one, two = (add_project(client, f"space/packages/{n}", minimal(n)) for n in ("one", "two"))
    assert client.finish("run", {"action": "add", "path": str(one), "packages": ["idna<3"]})["code"] == 0
    before = (root / "uv.lock").read_bytes()
    d = client.call(f"project?path={quote(str(one))}")[1]
    assert d["locked"] and d["environment"] and [p["name"] for p in d["packages"]] == ["idna"]
    job = client.finish("run", {"action": "add", "path": str(two), "packages": ["iniconfig"]})
    assert job["code"] == 0 and (root / "uv.lock").read_bytes() != before
    assert client.finish("undo", {"id": job["id"]})["code"] == 0
    assert (root / "uv.lock").read_bytes() == before and "iniconfig" not in (two / "pyproject.toml").read_text()


def test_undo_takes_a_new_lock_file_away(client):
    folder = add_project(client, "fresh", minimal("fresh"))
    job = client.finish("run", {"action": "add", "path": str(folder), "packages": ["iniconfig"]})
    assert job["code"] == 0 and (folder / "uv.lock").exists()
    undone = client.finish("undo", {"id": job["id"]})
    assert undone["code"] == 0 and not undone["undo"] and not (folder / "uv.lock").exists()
    assert (folder / "pyproject.toml").read_text() == minimal("fresh")


def wait(client, job):
    while job["code"] is None:
        time.sleep(0.05)
        job = client.call(f"job?id={job['id']}")[1]
    return job


def test_one_thing_at_a_time_in_a_project(client, monkeypatch, tmp_path):
    path = str(client.demo)
    done = client.finish("run", {"action": "remove", "path": path, "name": "rich"})
    files = jobs.snapshot(path)
    go = slow(monkeypatch, tmp_path)
    running = client.call("run", {"action": "sync", "path": path})[1]
    for name, values in (("run", {"action": "sync", "path": path}), ("undo", {"id": done["id"]}), ("delete-environment", {"path": path})):
        status, answer = client.call(name, values)
        assert status == 400 and "still working" in answer["error"], name
    assert jobs.snapshot(path) == files and (client.demo / ".venv" / "pyvenv.cfg").exists()
    go.touch()
    assert wait(client, running)["code"] == 0
    assert client.call("delete-environment", {"path": path})[0] == 200


def test_starts_only_one_of_many_at_once(monkeypatch, tmp_path):
    go = slow(monkeypatch, tmp_path)
    monkeypatch.setattr(jobs, "snapshot", lambda project: time.sleep(0.2))
    every, refused = jobs.Jobs(), []

    def start():
        try:
            every.start(["sync"], str(tmp_path))
        except RuntimeError as error:
            refused.append(error)

    threads = [threading.Thread(target=start) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    go.touch()
    assert len(every.jobs) == 1 and len(refused) == 7


def test_stops_a_command(client, monkeypatch, tmp_path):
    slow(monkeypatch, tmp_path)
    job = client.call("run", {"action": "sync", "path": str(client.demo)})[1]
    while not client.call(f"job?id={job['id']}")[1]["output"]:
        time.sleep(0.05)
    assert client.call("stop", {"id": job["id"]}) == (200, True)
    assert wait(client, job)["code"] != 0


def test_a_command_always_ends(client, monkeypatch):
    real = jobs.snapshot
    calls = []

    def fails_the_second_time(project):
        calls.append(project)
        if len(calls) == 2:
            raise PermissionError("no access")
        return real(project)

    monkeypatch.setattr(jobs, "snapshot", fails_the_second_time)
    job = client.call("run", {"action": "sync", "path": str(client.demo)})[1]
    end = time.time() + 60
    while job["code"] is None and time.time() < end:
        time.sleep(0.1)
        job = client.call(f"job?id={job['id']}")[1]
    assert job["code"] and "no access" in job["output"]
    assert client.finish("run", {"action": "sync", "path": str(client.demo)})["code"] == 0


def test_does_not_delete_through_a_link(client):
    folder = add_project(client, "linked", minimal("linked"))
    try:
        (folder / ".venv").symlink_to(client.demo / ".venv", target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    status, answer = client.call("delete-environment", {"path": str(folder)})
    assert status == 400 and "no environment of its own" in answer["error"]
    assert (client.demo / ".venv" / "pyvenv.cfg").exists()


def test_tools_are_shown_without_network(client, monkeypatch):
    def query(arguments, cwd=None):
        if "--outdated" in arguments:
            raise RuntimeError("no network")
        return "ruff v0.9.0\n- ruff\n"

    monkeypatch.setattr(jobs, "query", query)
    assert client.call("tools") == (200, [{"name": "ruff", "version": "0.9.0", "latest": "", "commands": ["ruff"]}])


def test_a_managed_python_is_known_by_its_real_place(client, monkeypatch, tmp_path):
    real = tmp_path / "pythons" / "cpython-3.14" / "python"
    real.parent.mkdir(parents=True)
    real.touch()
    link = tmp_path / "python3.14"
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("this account may not make links")
    listed = [{"key": "k", "version": "3.14.0", "path": str(link), "implementation": "cpython", "variant": "default"}]
    monkeypatch.setattr(jobs, "query", lambda arguments, cwd=None: str(tmp_path / "pythons") if "dir" in arguments else json.dumps(listed))
    assert client.call("pythons")[1]["installed"][0]["managed"]


def test_does_not_clean_the_cache_it_runs_from(client, monkeypatch):
    monkeypatch.setattr(jobs, "query", lambda *_, **__: str(Path(server.__file__).parents[1]))
    for action in ("cache-clean", "cache-prune"):
        status, answer = client.call("run", {"action": action})
        assert status == 400 and "Stop uvdesk, then run: uv cache" in answer["error"]


def test_folders_added_before_are_kept(tmp_path):
    """Started with a folder on the command line, or two uvdesk at once: the saved list belongs to both."""
    config = tmp_path / "config.json"
    old, now, new = (str((tmp_path / n).resolve()) for n in ("old", "now", "new"))
    for folder in (old, now, new):
        Path(folder).mkdir()
    server.App([], config).add_folder({"folder": old})
    app = server.App([now], config)
    app.add_folder({"folder": new})
    assert app.folders == [now, new] and server.saved_folders(config) == [old, new]
    app.remove_folder({"folder": now})
    assert app.folders == [new] and server.saved_folders(config) == [old, new]
    config.write_text('{"folders": 5}')
    assert server.saved_folders(config) == []


def raw(client, method, path, **headers):
    connection = http.client.HTTPConnection(client.base.removeprefix("http://"), timeout=10)
    connection.request(method, path, headers=headers)
    answer = connection.getresponse()
    return answer.status, answer.read()


def test_gives_out_only_its_own_files(client):
    assert raw(client, "GET", "/")[0] == raw(client, "GET", "/app.js")[0] == 200
    for path in ("/../server.py", "/..", "/.", "/%2e%2e/server.py", "/static/app.js", "//etc/passwd", "/..\\server.py", "/C:server.py", "/app.js::$DATA"):
        assert raw(client, "GET", path)[0] == 404, path
    assert raw(client, "GET", "/", Host="evil.example")[0] == 404


def test_refuses_a_strange_length(client):
    for length in ("-1", "x", "99999999"):
        assert raw(client, "POST", "/api/run", **{"Content-Length": length, "X-Token": client.token})[0] == 413


def test_finds_projects_with_spaces_and_other_letters(client):
    folder = add_project(client, "my project 项目 é", minimal("spaced"))
    assert client.finish("run", {"action": "add", "path": str(folder), "packages": ["iniconfig"]})["code"] == 0
    assert [p["name"] for p in client.call(f"project?path={quote(str(folder))}")[1]["packages"]] == ["iniconfig"]


def test_many_projects(client):
    for n in range(150):
        folder = client.demo.parent / f"n{n}"
        folder.mkdir()
        (folder / "pyproject.toml").write_text(minimal(f"n{n}"))
    start = time.time()
    assert len(client.call("projects")[1]) == 151 and time.time() - start < 10
