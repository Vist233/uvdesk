"""Reads projects and environments from disk. Nothing here changes a file or starts uv."""

import os
import re
import tomllib
from pathlib import Path

SKIP = {
    "node_modules", "site-packages", "__pycache__", "Library", "AppData", "Applications", "dist", "build", "target",
    "venv", "env", "vendor", "snap",
}
MAX_DEPTH = 6


def normal(name):
    """The form in which package names are compared (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_toml(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def find_projects(folder, max_depth=MAX_DEPTH):
    """Folders below `folder` that hold a pyproject.toml with a project in it, or an environment."""
    found = []
    stack = [(Path(folder), 0)]
    while stack:
        here, depth = stack.pop()
        try:
            entries = list(os.scandir(here))
        except OSError:
            continue
        names = {e.name for e in entries}
        if ".venv" in names or "uv.lock" in names or ("pyproject.toml" in names and "project" in read_toml(here / "pyproject.toml")):
            found.append(here)
        if depth >= max_depth:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.name in SKIP:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append((Path(entry.path), depth + 1))
            except OSError:
                continue
    return sorted(found)


def folder_size(path):
    """Bytes used on disk. Files that uv links from its cache are counted in full."""
    total = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def environment(project):
    """The project's .venv, or None."""
    venv = Path(project) / ".venv"
    config = venv / "pyvenv.cfg"
    if not config.is_file():
        return None
    values = {}
    for line in config.read_text(encoding="utf-8", errors="replace").splitlines():
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return {"path": str(venv), "python": values.get("version_info") or values.get("version") or "", "changed": config.stat().st_mtime}


def site_packages(project):
    venv = Path(project) / ".venv"
    places = [venv / "Lib" / "site-packages", *sorted(venv.glob("lib/python*/site-packages"))]
    return next((p for p in places if p.is_dir()), None)


def installed(project):
    """Installed packages with the size of their files, from each package's own RECORD."""
    root = site_packages(project)
    if root is None:
        return {}
    result = {}
    for info in root.glob("*.dist-info"):
        name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
        size = 0
        try:
            lines = (info / "RECORD").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        for line in lines:
            parts = line.rsplit(",", 2)
            if len(parts) == 3 and parts[2].isdigit():
                size += int(parts[2])
        result[normal(name)] = {"name": name, "version": version, "size": size}
    return result


REQUIREMENT = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*([^;]*)")


def requirement(text):
    """Splits 'httpx[http2]>=0.27; python_version>"3.8"' into name, extras and version range."""
    match = REQUIREMENT.match(text)
    if not match:
        return None
    return {"name": match[1], "extras": match[2] or "", "range": match[3].strip(), "text": text}


def direct_dependencies(pyproject):
    """What the project asks for itself. `where` is '' for normal, 'group:x' or 'extra:x' for the others."""
    project = pyproject.get("project", {})
    lists = [("", project.get("dependencies", []))]
    lists += [(f"extra:{k}", v) for k, v in project.get("optional-dependencies", {}).items()]
    lists += [(f"group:{k}", v) for k, v in pyproject.get("dependency-groups", {}).items()]
    old = pyproject.get("tool", {}).get("uv", {}).get("dev-dependencies", [])
    lists.append(("group:dev", old))
    result = []
    for where, items in lists:
        for item in items:
            parsed = requirement(item) if isinstance(item, str) else None
            if parsed:
                result.append({**parsed, "where": where})
    return result


def source_kind(source):
    for kind in ("registry", "git", "url", "path", "directory", "editable", "virtual"):
        if kind in source:
            return kind
    return "unknown"


def lock_packages(lock):
    """Packages of uv.lock with the names each one needs."""
    result = []
    for package in lock.get("package", []):
        needs = list(package.get("dependencies", []))
        for extra in package.get("optional-dependencies", {}).values():
            needs += extra
        for group in package.get("dev-dependencies", {}).values():
            needs += group
        result.append({
            "name": package["name"],
            "version": package.get("version", ""),
            "source": source_kind(package.get("source", {})),
            "needs": sorted({n["name"] for n in needs}),
        })
    return result


def summary(project):
    """One line for the project list. Fast: no sizes."""
    project = Path(project)
    pyproject = read_toml(project / "pyproject.toml")
    info = pyproject.get("project", {})
    venv = environment(project)
    return {
        "path": str(project),
        "name": info.get("name") or project.name,
        "version": info.get("version", ""),
        "requires": info.get("requires-python", ""),
        "direct": len(direct_dependencies(pyproject)),
        "managed": bool(info),
        "locked": (project / "uv.lock").is_file(),
        "python": venv["python"] if venv else "",
        "environment": bool(venv),
    }


def details(project):
    project = Path(project)
    pyproject = read_toml(project / "pyproject.toml")
    have = installed(project)
    packages = {}
    for package in lock_packages(read_toml(project / "uv.lock")):
        if package["source"] in ("editable", "virtual", "directory"):
            continue
        packages[normal(package["name"])] = {**package, "installed": "", "size": 0}
    for key, package in have.items():
        entry = packages.setdefault(key, {"name": package["name"], "version": package["version"], "source": "environment", "needs": []})
        entry.update(installed=package["version"], size=package["size"])
    own = normal(pyproject.get("project", {}).get("name", ""))
    packages.pop(own, None)
    return {
        **summary(project),
        "description": pyproject.get("project", {}).get("description", ""),
        "dependencies": direct_dependencies(pyproject),
        "packages": sorted(packages.values(), key=lambda p: normal(p["name"])),
        "scripts": sorted(pyproject.get("project", {}).get("scripts", {})),
    }
