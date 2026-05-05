from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path


def pick_editor() -> str:
    env = os.environ.get("EDITOR")
    if env:
        return env
    if shutil.which("code"):
        return "code -w"
    return "nano"


def build_editor_argv(path: str | Path) -> list[str]:
    return [*shlex.split(pick_editor()), str(path)]


def open_in_editor(path: str | Path) -> int:
    """Spawn the user's editor and block until it exits.

    Returns the editor's exit code. If the editor is non-blocking
    (e.g., GUI editor without a wait flag), the caller should fall
    back to a 'press Enter when done' prompt.
    """
    argv = build_editor_argv(path)
    return subprocess.run(argv, check=False).returncode
