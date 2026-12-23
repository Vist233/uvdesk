import json
from urllib.parse import quote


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
    assert client.call("delete-environment", {"path": str(tmp_path)})[0] == 400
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
