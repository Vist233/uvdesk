<div align="center">
<img src="src/uvdesk/static/icon.svg" width="76" alt="">

# uvdesk

**The missing interface for [uv](https://github.com/astral-sh/uv).**<br>
See every Python project on your computer, what is in it, what is old, what is unsafe, and what eats your disk.

English | [简体中文](README.zh-CN.md)

<img src="docs/project-en.png" width="900" alt="A project in uvdesk: a map of package sizes and a table with versions, newer versions and known vulnerabilities">
</div>

## Start

You have uv already, so there is nothing to install:

```sh
uvx --from git+https://github.com/Vist233/uvdesk uvdesk ~/code
```

`~/code` is the folder with your projects. To keep it: `uv tool install git+https://github.com/Vist233/uvdesk`, then run `uvdesk ~/code`. Folders you add in the window are remembered, so later `uvdesk` is enough.

## What it does

- **Projects.** Finds them below your folders, up to six levels deep, workspaces too. Add, remove and upgrade packages with a click, in any dependency group.
- **"Why is this here?"** Click a package and see the chain that brought it in, for example `httpx → httpcore`.
- **Outdated packages**, and which of them your own version limit holds back.
- **Security check.** Known vulnerabilities and the version that fixes them (`uv audit`).
- **A map of your environment.** Which packages take the space.
- **Disk space.** Every `.venv` with its size. Delete the ones you do not need; Sync brings them back from `uv.lock`.
- **Tools and Python versions.** Install, upgrade, uninstall.
- **Undo.** The change you just made to a project can be taken back: `pyproject.toml` and `uv.lock` return to what they were.
- **It shows the command.** Each click prints the exact `uv` command and its output, so you can learn it or put it in a script.

<div align="center"><img src="docs/disk-en.png" width="900" alt="The disk space page: size of the uv cache and of each environment"></div>

## Good to know

- It is a small Python program without dependencies. It runs `uv` for you and never edits your files in any other way, except for Undo and for
  deleting an environment when you ask for it.
- Everything stays on your computer. It listens on `127.0.0.1` only, behind a token that changes at every start. It has no telemetry. It connects to PyPI to
  look up packages; uv itself connects to the package index and, for the security check, to [OSV](https://osv.dev).
- Linux, macOS and Windows; Python 3.11 or newer (uv fetches one if needed). The interface is in English and Chinese.
- It reads some output that uv still calls experimental (`audit`, JSON lists). If a new uv version breaks something, please open an issue.
- It needs a recent uv. An old one lacks some commands (`uv audit`, for example); uvdesk then shows the error of uv. Then update uv.
- Sync, Upgrade, Remove and Undo use the plain `uv sync`, which removes packages that you installed by hand or for an extra or an optional group.
  uvdesk names them and asks first.
- Started with `uvx`, uvdesk itself runs from the uv cache, so it cannot empty that cache. It tells you the command to run afterwards.
- Sizes count files that uv shares between the cache and environments in both places.
- pip, Poetry and Conda projects are not managed. Packages in a folder with only a `.venv` are shown, but cannot be changed.

uvdesk is an independent project, not made or endorsed by Astral.

## Work on it

```sh
uv sync && uv run playwright install chromium
uv run pytest                       # real uv, real browser, throwaway projects
uv run uvdesk ~/code
```

The interface is plain JavaScript in `src/uvdesk/static`, without a build step. The only commands it can start are listed in `src/uvdesk/commands.py`.

MIT licence.
