"""Reads projects and environments from disk. Nothing here changes a file or starts uv."""

import glob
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


def read_project(folder):
    """The pyproject.toml of a folder, and in words what is wrong with it."""
    try:
        data = tomllib.loads((Path(folder) / "pyproject.toml").read_text(encoding="utf-8"))
        normal(data.get("project", {}).get("name", ""))
        direct_dependencies(data)
        return data, ""
    except FileNotFoundError:
        return {}, ""
    except (OSError, ValueError) as error:
        return {}, f"pyproject.toml: {error}"
    except (TypeError, AttributeError):
        return {}, "pyproject.toml: a value has the wrong type"


def home(project):
    """The folder with the project's uv.lock and .venv: its workspace, or the project itself."""
    project = Path(project)
    for folder in (project, *project.parents):
        try:
            workspace = read_toml(folder / "pyproject.toml").get("tool", {}).get("uv", {}).get("workspace")
            if workspace is None:
                continue
            members, others = ({os.path.normpath(folder / found) for pattern in workspace.get(key, [])
                                for found in glob.glob(pattern, root_dir=folder, recursive=True)} for key in ("members", "exclude"))
        except (TypeError, AttributeError):
            continue
        return folder if folder == project or str(project) in members - others else project
    return project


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
        if ".venv" in names or "uv.lock" in names or ("pyproject.toml" in names and is_project(here)):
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


def is_project(folder):
    data, problem = read_project(folder)
    return "project" in data or bool(problem)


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
    """Splits 'httpx[http2]>=0.27; python_version>"3.8"' into name, extras, version range and marker."""
    match = REQUIREMENT.match(text)
    if not match:
        return None
    return {"name": match[1], "extras": match[2] or "", "range": match[3].strip(), "marker": text[match.end():].lstrip("; ")}


def allows(limit, version):
    """False when a version range such as '>=2,<3' shuts this version out. Lower limits do not matter for a newer version."""
    def numbers(text):
        epoch, _, rest = text.rpartition("!")
        found = re.match(r"[0-9]+(\.[0-9]+)*", rest)
        return [int(epoch or 0), *map(int, found[0].split("."))] if found else [0]

    if limit.startswith("@"):
        return True
    for sign, bound in re.findall(r"(===|==|~=|<=|<)\s*v?([^\s,;)]+)", limit):
        have, wanted = numbers(version), numbers(bound)
        prefix = wanted[:-1] if sign == "~=" else wanted
        size = max(len(have), len(wanted))
        have, wanted = have + [0] * (size - len(have)), wanted + [0] * (size - len(wanted))
        if sign == "~=" or bound.endswith(".*"):
            good = have[:len(prefix)] == prefix
        elif sign == "<":
            good = have < wanted
        elif sign == "<=":
            good = have <= wanted
        else:
            good = have == wanted and ("post" in version) == ("post" in bound)
        if not good:
            return False
    return True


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


def loose(own, pyproject, lock, have):
    """Installed packages that a plain `uv sync` takes away: installed by hand, or for an extra or a group that is not installed by default."""
    locked = {}
    for package in lock.get("package", []):
        locked.setdefault(normal(package["name"]), []).append(package)
    default = pyproject.get("tool", {}).get("uv", {}).get("default-groups", ["dev"])
    wanted = [] if lock else direct_dependencies(pyproject)
    for package in locked.get(own, []):
        wanted += package.get("dependencies", [])
        for group, needs in package.get("dev-dependencies", {}).items():
            if default == "all" or normal(group) in map(normal, default):
                wanted += needs
    kept, own_extras = {own, "pip", "setuptools", "wheel"}, set()
    while wanted:
        need = wanted.pop()
        name = normal(need["name"])
        if name == own:  # a group can ask for an extra of its own project
            extras = set(need.get("extra", [])) - own_extras
            own_extras |= extras
        elif name in kept:
            continue
        kept.add(name)
        for package in locked.get(name, []):
            for extra, needs in package.get("optional-dependencies", {}).items():
                if name != own or extra in extras:
                    wanted += needs
            wanted += package.get("dependencies", []) if name != own else []
    return sorted(package["name"] for name, package in have.items() if name not in kept)


def summary(project):
    """One line for the project list. Fast: no sizes."""
    project = Path(project)
    pyproject, problem = read_project(project)
    info = pyproject.get("project", {})
    venv = environment(home(project))
    return {
        "path": str(project),
        "name": info.get("name") or project.name,
        "version": info.get("version", ""),
        "requires": info.get("requires-python", ""),
        "direct": len(direct_dependencies(pyproject)),
        "managed": bool(info),
        "problem": problem,
        "locked": (home(project) / "uv.lock").is_file(),
        "python": venv["python"] if venv else "",
        "environment": bool(venv),
    }


def details(project):
    project = Path(project)
    pyproject, _ = read_project(project)
    have = installed(home(project))
    lock = read_toml(home(project) / "uv.lock")
    packages = {}
    for package in lock_packages(lock):
        key = normal(package["name"])
        if package["source"] in ("editable", "virtual", "directory"):
            continue
        if key in packages and package["version"] != have.get(key, {}).get("version"):
            continue  # one name can have several versions, for different systems; the installed one counts
        packages[key] = {**package, "installed": "", "size": 0}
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
        "loose": loose(own, pyproject, lock, have),
    }
