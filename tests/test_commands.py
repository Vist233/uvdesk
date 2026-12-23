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
