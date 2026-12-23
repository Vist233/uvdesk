"""Runs uv, keeps its output for the window, and can put a project's files back."""

import itertools
import os
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

FILES = ("pyproject.toml", "uv.lock", ".python-version")
QUERY_TIMEOUT = 180


class UvMissing(RuntimeError):
    pass


def uv_path():
    found = os.environ.get("UV") or shutil.which("uv")
    if not found:
        raise UvMissing("uv was not found. Install it: https://docs.astral.sh/uv/getting-started/installation/")
    return found


def clean_environment():
    """uvx starts us inside its own environment; uv must not take that for the project's."""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "UV_PROJECT")}
    env.update(NO_COLOR="1", UV_NO_PROGRESS="1", PYTHONIOENCODING="utf-8")
    return env


def query(arguments, cwd=None):
    """Runs a uv command that only reads. Returns its standard output, raises with uv's own message."""
    done = subprocess.run([uv_path(), *arguments], cwd=cwd, env=clean_environment(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=QUERY_TIMEOUT)
    if done.returncode and not done.stdout.strip():
        raise RuntimeError(done.stderr.strip() or f"uv ended with code {done.returncode}")
    return done.stdout


def snapshot(project):
    return {name: (Path(project) / name).read_bytes() if (Path(project) / name).is_file() else None for name in FILES}


class Job:
    def __init__(self, number, arguments, project):
        self.id = number
        self.project = project
        self.command = shlex.join(["uv", *arguments])
        self.arguments = arguments
        self.output = ""
        self.code = None
        self.before = snapshot(project) if project else None
        self.after = None
        self.undone = False
        self.process = None

    def run(self):
        try:
            self.process = subprocess.Popen([uv_path(), *self.arguments], cwd=self.project, env=clean_environment(),
                                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace")
            for line in self.process.stdout:
                self.output += line
            code = self.process.wait()
        except (OSError, UvMissing) as error:
            self.output += f"{error}\n"
            code = 127
        if self.project:
            self.after = snapshot(self.project)
        self.code = code

    def can_undo(self):
        return bool(self.project and self.code is not None and not self.undone and self.after != self.before)

    def view(self):
        return {"id": self.id, "command": self.command, "project": self.project, "output": self.output, "code": self.code,
                "undo": self.can_undo()}


class Jobs:
    def __init__(self):
        self.numbers = itertools.count(1)
        self.jobs = {}

    def start(self, arguments, project=None):
        if project and any(j.project == project and j.code is None for j in self.jobs.values()):
            raise RuntimeError("uv is still working on this project")
        job = Job(next(self.numbers), arguments, project)
        self.jobs[job.id] = job
        threading.Thread(target=job.run, daemon=True).start()
        return job

    def stop(self, number):
        job = self.jobs[number]
        if job.code is None and job.process:
            job.process.terminate()

    def undo(self, number):
        """Puts the project files back as they were before the job, then syncs the environment to them."""
        job = self.jobs[number]
        if not job.can_undo():
            raise RuntimeError("there is nothing to undo")
        if snapshot(job.project) != job.after:
            raise RuntimeError("the project files were changed after this command, so undo would lose those changes")
        for name, content in job.before.items():
            path = Path(job.project) / name
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
        job.undone = True
        frozen = ["--frozen"] if job.before["uv.lock"] is not None else []
        return self.start(["sync", *frozen], job.project)
