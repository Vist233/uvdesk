"""The local web server. It listens on 127.0.0.1 only and answers nobody who does not have the token from the start address."""

import hmac
import json
import os
import re
import secrets
import shutil
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__, commands, jobs, scan

STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
MAX_BODY = 100_000
OUTDATED = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])? v(\S+).*?\(latest: v([^)\s]+)\)")
TOOL = re.compile(r"(\S+) v(\S+)(.*)")
BRACKET = re.compile(r"\[([^\]]+)\]")


def saved_folders(config):
    try:
        return [f for f in json.loads(config.read_text(encoding="utf-8"))["folders"] if isinstance(f, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


class App:
    def __init__(self, folders, config):
        self.token = secrets.token_urlsafe(24)
        self.config = config
        self.folders = folders
        self.projects = set()
        self.jobs = jobs.Jobs()

    # Reading

    def state(self, _):
        return {"version": __version__, "uv": jobs.query(["--version"]).split()[1], "folders": self.folders}

    def list_projects(self, _):
        found = {str(p) for folder in self.folders for p in scan.find_projects(folder)}
        self.projects = found
        return [scan.summary(p) for p in sorted(found)]

    def project(self, values):
        path = values.get("path")
        if path not in self.projects:
            raise commands.Refused("not a project in one of your folders")
        return path

    def details(self, values):
        return scan.details(self.project(values))

    def outdated(self, values):
        path = self.project(values)
        text = jobs.query(["tree", "--outdated", "--no-dedupe", "--all-groups", "--frozen"], cwd=path)
        limits = [(scan.normal(d["name"]), d["range"]) for d in scan.direct_dependencies(scan.read_project(path)[0])]
        return {scan.normal(name): {"latest": latest, "held": [limit for own, limit in limits if own == scan.normal(name) and not scan.allows(limit, latest)]}
                for name, _, latest in OUTDATED.findall(text)}

    def audit(self, values):
        path = self.project(values)
        report = json.loads(jobs.query(["audit", "--frozen", "--output-format", "json"], cwd=path))
        result, seen = [], set()
        for v in report.get("vulnerabilities", []):
            name = scan.normal(v["dependency"]["name"])
            known = {(name, i) for i in (v.get("id"), *(v.get("aliases") or []))}
            if not known & seen:  # uv lists one hole once for every database that has it
                result.append({"name": name, "id": v.get("display_id") or v.get("id", ""), "summary": v.get("summary") or "", "fixed": v.get("fix_versions") or []})
            seen |= known
        return result

    def tools(self, _):
        result = []
        try:
            newer = jobs.query(["tool", "list", "--outdated"])
        except RuntimeError:  # no network: the tools can still be shown
            newer = ""
        for line in newer.splitlines():
            match = TOOL.match(line)
            if match and not line.startswith("-"):
                latest = next((b.removeprefix("latest: ") for b in BRACKET.findall(match[3]) if b.startswith("latest: ")), "")
                result.append({"name": match[1], "version": match[2], "latest": latest, "commands": []})
        every = {}
        name = None
        for line in jobs.query(["tool", "list"]).splitlines():
            match = TOOL.match(line)
            if line.startswith("- ") and name:
                every[name]["commands"].append(line[2:].strip())
            elif match:
                name = match[1]
                every[name] = {"name": name, "version": match[2], "latest": "", "commands": []}
        for tool in result:
            if tool["name"] in every:
                every[tool["name"]]["latest"] = tool["latest"]
        return list(every.values())

    def pythons(self, _):
        managed = Path(jobs.query(["python", "dir"]).strip()).resolve()
        installed, available, seen = [], [], set()
        for python in json.loads(jobs.query(["python", "list", "--output-format", "json"])):
            entry = {k: python.get(k) for k in ("key", "version", "path", "implementation", "variant")}
            if python.get("path"):
                real = str(Path(python["path"]).resolve())
                if real not in seen:
                    seen.add(real)
                    installed.append({**entry, "managed": Path(real).is_relative_to(managed)})
            else:
                available.append(entry)
        return {"installed": installed, "available": available}

    def disk(self, _):
        cache = jobs.query(["cache", "dir"]).strip()
        rows = []
        for path in sorted(self.projects):
            venv = scan.environment(path)
            if venv:
                rows.append({"project": path, "name": scan.summary(path)["name"], "size": scan.folder_size(venv["path"]),
                             "python": venv["python"], "changed": venv["changed"], "locked": (Path(path) / "uv.lock").is_file()})
        return {"cache": {"path": cache, "size": scan.folder_size(cache)}, "environments": sorted(rows, key=lambda r: -r["size"])}

    def pypi(self, values):
        name = commands.checked(commands.NAME, values.get("name"), "package")
        request = urllib.request.Request(f"https://pypi.org/pypi/{name}/json", headers={"User-Agent": f"uvdesk/{__version__}"})
        try:
            with urllib.request.urlopen(request, timeout=15) as answer:
                data = json.load(answer)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
        info = data["info"]
        dated = [(files[0]["upload_time_iso_8601"], version) for version, files in data["releases"].items() if files and not files[0].get("yanked")]
        return {
            "name": info["name"], "version": info["version"], "summary": info["summary"] or "",
            "license": (info.get("license_expression") or info.get("license") or "").split("\n")[0][:60],
            "requires": info.get("requires_python") or "",
            "versions": [{"version": v, "date": d[:10]} for d, v in sorted(dated, reverse=True)[:60]],
        }

    def job(self, values):
        return self.jobs.jobs[int(values["id"])].view()

    # Changing

    def run(self, values):
        arguments, needs_project = commands.build(values.get("action"), values)
        if arguments[0] == "cache" and STATIC.resolve().is_relative_to(Path(jobs.query(["cache", "dir"]).strip()).resolve()):
            raise commands.Refused("uvdesk was started with uvx, so it runs from the cache itself and uv would wait for it to end.\n"
                                   f"Stop uvdesk, then run: uv {' '.join(arguments)}")
        return self.jobs.start(arguments, self.project(values) if needs_project else None).view()

    def undo(self, values):
        return self.jobs.undo(int(values["id"])).view()

    def stop(self, values):
        self.jobs.stop(int(values["id"]))
        return True

    def delete_environment(self, values):
        path = self.project(values)
        venv = Path(path) / ".venv"
        if venv.is_symlink() or not (venv / "pyvenv.cfg").is_file():
            raise commands.Refused("this folder has no environment of its own")
        home = self.jobs.take(path)
        try:
            shutil.rmtree(venv)
        finally:
            self.jobs.busy.discard(home)
        return True

    def add_folder(self, values):
        folder = Path(str(values.get("folder", ""))).expanduser()
        if not folder.is_absolute() or not folder.is_dir():
            raise commands.Refused(f"no such folder: {folder}")
        folder = str(folder.resolve())
        if folder not in self.folders:
            self.folders.append(folder)
        self.save([*(f for f in saved_folders(self.config) if f != folder), folder])
        return self.folders

    def remove_folder(self, values):
        self.folders = [f for f in self.folders if f != values.get("folder")]
        self.save([f for f in saved_folders(self.config) if f != values.get("folder")])
        return self.folders

    def save(self, folders):
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text(json.dumps({"folders": folders}, indent=2), encoding="utf-8")


GET = {"state": App.state, "projects": App.list_projects, "project": App.details, "outdated": App.outdated, "audit": App.audit,
       "tools": App.tools, "pythons": App.pythons, "disk": App.disk, "pypi": App.pypi, "job": App.job}
POST = {"run": App.run, "undo": App.undo, "stop": App.stop, "delete-environment": App.delete_environment,
        "add-folder": App.add_folder, "remove-folder": App.remove_folder}


class Handler(BaseHTTPRequestHandler):
    app = None
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """A web page elsewhere can point its own host name at 127.0.0.1; the Host header gives it away."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def allowed(self):
        return self.local() and hmac.compare_digest(self.headers.get("X-Token", "").encode(), self.app.token.encode())

    def call(self, table, name, values):
        if not self.allowed():
            return self.answer(403, {"error": "open uvdesk with the address printed in the terminal"})
        if name not in table:
            return self.answer(404, {"error": "unknown request"})
        try:
            self.answer(200, table[name](self.app, values))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:  # every failure is shown in the window, with uv's own words
            self.answer(400, {"error": str(error) or type(error).__name__})

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path.startswith("/api/"):
            return self.call(GET, url.path[5:], {k: v[0] for k, v in parse_qs(url.query).items()})
        name = url.path.lstrip("/") or "index.html"
        if not self.local() or name not in os.listdir(STATIC):  # never join a name from outside: "C:x" is a path on Windows
            return self.answer(404, {"error": "not found"})
        file = STATIC / name
        self.answer(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

    def do_POST(self):
        length = self.headers.get("Content-Length") or "0"
        length = int(length) if length.isdecimal() else MAX_BODY + 1
        if length > MAX_BODY:
            self.close_connection = True
            return self.answer(413, {"error": "too large"})
        try:
            values = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            values = None
        if not isinstance(values, dict):
            return self.answer(400, {"error": "not valid JSON"})
        self.call(POST, urlsplit(self.path).path.removeprefix("/api/"), values)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two programs share one port

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def create(folders, config, port=0):
    app = App(folders, config)
    server = Server(("127.0.0.1", port), type("BoundHandler", (Handler,), {"app": app}))
    return server, f"http://127.0.0.1:{server.server_address[1]}/#{app.token}"
