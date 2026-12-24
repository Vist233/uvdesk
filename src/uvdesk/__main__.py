"""uvdesk [FOLDER ...]: starts the interface and opens it in the browser."""

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__, jobs, server


def config_file():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or Path.home()
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "uvdesk" / "config.json"


def main():
    parser = argparse.ArgumentParser(prog="uvdesk", description="An interface for uv, in your browser, on your own computer.")
    parser.add_argument("folder", nargs="*", type=Path, help="where to look for projects (default: the folders added before, or this folder)")
    parser.add_argument("--port", type=int, default=0, help="default: any free port")
    parser.add_argument("--no-browser", action="store_true", help="only print the address")
    parser.add_argument("--version", action="version", version=f"uvdesk {__version__}")
    options = parser.parse_args()

    for folder in options.folder:
        if not folder.is_dir():
            parser.error(f"no such folder: {folder}")
    try:
        jobs.uv_path()
    except jobs.UvMissing as error:
        sys.exit(str(error))

    config = config_file()
    folders = [str(f.resolve()) for f in options.folder] or [f for f in server.saved_folders(config) if Path(f).is_dir()] or [str(Path.cwd())]
    try:
        running, address = server.create(folders, config, options.port)
    except (OSError, OverflowError) as error:
        sys.exit(f"uvdesk cannot use port {options.port}: {error}")
    print(f"uvdesk is running at {address}\nStop it with Ctrl+C.", flush=True)
    if not options.no_browser:
        threading.Thread(target=webbrowser.open, args=(address,), daemon=True).start()  # some browsers block until they are closed
    try:
        running.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
