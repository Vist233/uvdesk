"""Runs uv, keeps its output for the window, and can put a project's files back."""

import itertools
import os
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

from . import scan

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
    files = Path(project) / "pyproject.toml", scan.home(project) / "uv.lock", Path(project) / ".python-version"
    return {file: file.read_bytes() if file.is_file() else None for file in files}


def restore(files):
    for file, content in files.items():
        if content is None:
            file.unlink(missing_ok=True)
        else:
            file.write_bytes(content)


class Job:
    def __init__(self, number, arguments, project):
        self.id = number
        self.project = project
        self.command = shlex.join(["uv", *arguments])
        self.arguments = arguments
        self.output = ""
        self.code = None
        self.home = str(scan.home(project)) if project else None
        self.before = snapshot(project) if project else None
        self.after = None
        self.unlock = None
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
        if self.unlock:
            self.unlock.unlink(missing_ok=True)
        if self.project:
            self.after = snapshot(self.project)
        return code

    def can_undo(self):
        return bool(self.project and self.code is not None and not self.undone and self.after != self.before)

    def view(self):
        return {"id": self.id, "command": self.command, "project": self.project, "output": self.output, "code": self.code,
                "undo": self.can_undo()}


class Jobs:
    def __init__(self):
        self.numbers = itertools.count(1)
        self.jobs = {}
        self.lock = threading.Lock()
        self.busy = set()

    def take(self, project):
        """One thing at a time in a folder with an environment. Returns that folder; give it back with `busy.discard`."""
        home = str(scan.home(project))
        with self.lock:
            if home in self.busy:
                raise RuntimeError("uv is still working on this project")
            self.busy.add(home)
        return home

    def start(self, arguments, project=None):
        home = self.take(project) if project else None
        try:
            return self.launch(arguments, project)
        except BaseException:
            self.busy.discard(home)
            raise

    def launch(self, arguments, project, unlock=None):
        job = Job(next(self.numbers), arguments, project)
        job.unlock = unlock
        self.jobs[job.id] = job
        threading.Thread(target=self.work, args=(job,), daemon=True).start()
        return job

    def work(self, job):
        code = 1
        try:
            code = job.run()
        except Exception as error:  # the window waits for the code, so there must always be one
            job.output += f"{error}\n"
        finally:
            self.busy.discard(job.home)
            job.code = code

    def stop(self, number):
        job = self.jobs[number]
        if job.code is None and job.process:
            job.process.terminate()

    def undo(self, number):
        """Puts the project files back as they were before the job, then syncs the environment to them."""
        job = self.jobs[number]
        if not job.can_undo():
            raise RuntimeError("there is nothing to undo")
        self.take(job.project)
        try:
            if snapshot(job.project) != job.after:
                raise RuntimeError("the project files were changed after this command, so undo would lose those changes")
            restore(job.before)
            job.undone = True
            lock = Path(job.home) / "uv.lock"
            if job.before[lock] is None:  # sync writes a uv.lock, but there was none
                return self.launch(["sync"], job.project, unlock=lock)
            return self.launch(["sync", "--frozen"], job.project)
        except BaseException:
            self.busy.discard(job.home)
            raise
