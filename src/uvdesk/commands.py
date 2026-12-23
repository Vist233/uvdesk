"""The only uv commands the interface can start. Every value from the browser is checked before it becomes an argument."""

import re

PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._ -]+\])?\s*((===|==|~=|!=|<=|>=|<|>)\s*[A-Za-z0-9.*+!_-]+\s*,?\s*)*")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
PYTHON = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]*")


class Refused(ValueError):
    """The browser asked for something that is not allowed."""


def checked(pattern, value, what):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused(f"not a valid {what}: {value!r}")
    return value


def place(where):
    """'' or 'group:test' or 'extra:web' as arguments of add and remove."""
    if not where:
        return []
    kind, _, name = str(where).partition(":")
    checked(NAME, name, "group")
    if kind == "group":
        return ["--group", name]
    if kind == "extra":
        return ["--optional", name]
    raise Refused(f"not a valid place: {where!r}")


def packages(values):
    if not isinstance(values, list) or not values:
        raise Refused("no package given")
    return [checked(PACKAGE, v.strip() if isinstance(v, str) else v, "package") for v in values]


# Commands that belong to a project, run in its folder.
PROJECT = {
    "add": lambda a: ["add", *place(a.get("where")), *packages(a.get("packages"))],
    "remove": lambda a: ["remove", *place(a.get("where")), checked(NAME, a.get("name"), "package")],
    "upgrade": lambda a: ["sync", "--upgrade-package", checked(NAME, a.get("name"), "package")],
    "upgrade-all": lambda a: ["sync", "--upgrade"],
    "sync": lambda a: ["sync"],
    "lock": lambda a: ["lock"],
    "pin": lambda a: ["python", "pin", checked(PYTHON, a.get("version"), "Python version")],
}

# Commands for the whole computer.
GLOBAL = {
    "tool-install": lambda a: ["tool", "install", *packages([a.get("name")])],
    "tool-upgrade": lambda a: ["tool", "upgrade", checked(NAME, a.get("name"), "tool")],
    "tool-upgrade-all": lambda a: ["tool", "upgrade", "--all"],
    "tool-uninstall": lambda a: ["tool", "uninstall", checked(NAME, a.get("name"), "tool")],
    "python-install": lambda a: ["python", "install", checked(PYTHON, a.get("version"), "Python version")],
    "python-uninstall": lambda a: ["python", "uninstall", checked(PYTHON, a.get("version"), "Python version")],
    "cache-prune": lambda a: ["cache", "prune"],
    "cache-clean": lambda a: ["cache", "clean"],
}


def build(action, arguments):
    """Returns (uv arguments, belongs to a project)."""
    if action in PROJECT:
        return PROJECT[action](arguments), True
    if action in GLOBAL:
        return GLOBAL[action](arguments), False
    raise Refused(f"unknown action: {action!r}")
