import pytest

from uvdesk import commands, scan, server


@pytest.mark.parametrize("action, arguments, expected", [
    ("add", {"packages": ["httpx[http2]>=0.27"]}, ["add", "httpx[http2]>=0.27"]),
    ("add", {"packages": ["a", "b==1.0"], "where": "group:dev"}, ["add", "--group", "dev", "a", "b==1.0"]),
    ("add", {"packages": ["numpy>=1.26,<3"]}, ["add", "numpy>=1.26,<3"]),
    ("remove", {"name": "rich", "where": "extra:cli"}, ["remove", "--optional", "cli", "rich"]),
    ("upgrade", {"name": "rich"}, ["sync", "--upgrade-package", "rich"]),
    ("python-install", {"version": "3.14"}, ["python", "install", "3.14"]),
])
def test_builds_commands(action, arguments, expected):
    assert commands.build(action, arguments)[0] == expected


@pytest.mark.parametrize("action, arguments", [
    ("add", {"packages": ["--index-url=https://example.org"]}),
    ("add", {"packages": ["https://example.org/x.whl"]}),
    ("add", {"packages": ["../x"]}),
    ("add", {"packages": []}),
    ("add", {"packages": ["rich"], "where": "group:--all"}),
    ("add", {"packages": ["rich"], "where": "other:x"}),
    ("remove", {"name": "-r"}),
    ("remove", {}),
    ("tool-install", {"name": None}),
    ("python-uninstall", {"version": "--all"}),
    ("publish", {}),
])
def test_refuses_everything_else(action, arguments):
    with pytest.raises(commands.Refused):
        commands.build(action, arguments)


def test_reads_requirements():
    assert scan.requirement('httpx[http2] >=0.27 ; python_version > "3.8"')["range"] == ">=0.27"
    assert scan.requirement("Ruff.Lsp")["name"] == "Ruff.Lsp"


def test_reads_outdated_lines():
    text = "demo v0.1.0\n├── requests[socks] v2.29.0 (latest: v2.34.2)\n│   └── idna v3.1 (extra: x) (latest: v3.10)\n└── rich v15.0.0\n"
    assert [(n, l) for n, _, l in server.OUTDATED.findall(text)] == [("requests", "2.34.2"), ("idna", "3.10")]


@pytest.mark.parametrize("limit, version, good", [
    (">=2,<9", "3.10", True), ("<2.30", "2.34.2", False), ("<=3.1", "3.1.0", True), ("<3", "3.0rc1", False), (">=1", "9", True),
    ("==1.0", "1.0.0", True), ("==1.0", "1.0.post1", False), ("==1.*", "1.9", True), ("==1.*", "2.0", False),
    ("~=1.4.2", "1.4.9", True), ("~=1.4.2", "1.5", False), ("~=1.4", "1.9", True), ("<2", "1!1.0", False), ("", "5", True),
    ("@ https://example.org/x.whl?a==1", "5", True),
])
def test_knows_when_a_limit_holds_a_version_back(limit, version, good):
    assert scan.allows(limit, version) is good


def test_knows_what_a_plain_sync_takes_away():
    need = lambda *names: [{"name": n} for n in names]
    lock = {"package": [
        {"name": "demo", "dependencies": need("a"), "optional-dependencies": {"web": need("w"), "cli": need("c")},
         "dev-dependencies": {"dev": [{"name": "demo", "extra": ["cli"]}, {"name": "d"}], "docs": need("s")}},
        {"name": "a", "dependencies": need("b"), "optional-dependencies": {"fast": need("f")}},
        *need("b", "c", "d", "f", "s", "w"),
    ]}
    have = {n: {"name": n} for n in ("demo", "a", "b", "c", "d", "f", "s", "w", "by-hand", "pip")}
    assert scan.loose("demo", {}, lock, have) == ["by-hand", "s", "w"]
    assert scan.loose("demo", {"tool": {"uv": {"default-groups": "all"}}}, lock, have) == ["by-hand", "w"]
    assert scan.loose("demo", {"project": {"dependencies": ["a>1"]}}, {}, {"a": {"name": "a"}, "x": {"name": "x"}}) == ["x"]


def test_finds_the_workspace_of_a_member(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\nexclude = ["packages/old"]\n')
    for name in ("packages/new", "packages/old", "other"):
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "pyproject.toml").write_text('[project]\nname = "x"\n')
    assert scan.home(tmp_path / "packages/new") == tmp_path and scan.home(tmp_path) == tmp_path
    assert scan.home(tmp_path / "packages/old") == tmp_path / "packages/old" and scan.home(tmp_path / "other") == tmp_path / "other"


def test_one_bad_project_does_not_hide_the_others(tmp_path):
    texts = {"a-broken": "[project\n", "b-shape": 'project = "x"\n', "c-list": "[project]\noptional-dependencies = []\n", "d-name": "[project]\nname = 5\n",
             "e-tool": 'tool = 1\n[project]\nname = "e"\n', "f-good": '[project]\nname = "good"\n', "g-other": "[tool.other]\n"}
    for name, text in texts.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "pyproject.toml").write_text(text)
    found = [scan.summary(p) for p in scan.find_projects(tmp_path)]
    assert [(p["name"], bool(p["problem"]), p["managed"]) for p in found] == [
        ("a-broken", True, False), ("b-shape", True, False), ("c-list", True, False), ("d-name", True, False), ("e-tool", True, False), ("good", False, True)]
    assert "line 1" in scan.details(tmp_path / "a-broken")["problem"]


def test_shows_the_installed_one_of_two_locked_versions(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n')
    (tmp_path / "uv.lock").write_text("".join(f'[[package]]\nname = "idna"\nversion = "{v}"\nsource = {{ registry = "x" }}\n' for v in ("3.1", "3.10")))
    info = tmp_path / ".venv" / "Lib" / "site-packages" / "idna-3.1.dist-info"
    info.mkdir(parents=True)
    assert [(p["version"], p["installed"]) for p in scan.details(tmp_path)["packages"]] == [("3.1", "3.1")]


def test_does_not_follow_links(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "pyproject.toml").write_text("[project]\n")
    try:
        (tmp_path / "a" / "loop").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    assert scan.find_projects(tmp_path) == [tmp_path / "a"]
