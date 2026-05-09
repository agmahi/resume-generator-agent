from __future__ import annotations

import subprocess
from collections.abc import Callable
from enum import Enum
from pathlib import Path

from rich.prompt import Prompt

from .editor import build_editor_argv
from .terminal import print_error, print_info, print_warn


class CheckpointAction(str, Enum):
    CONTINUE = "c"
    EDIT = "e"
    VIEW = "v"
    RETAILOR = "r"
    TIGHTEN = "t"
    BACK = "b"
    ABORT = "a"


def terminal_checkpoint_yneditabort(prompt_label: str) -> CheckpointAction:
    """Compact terminal prompt: [Y/n/edit/abort]. Enter = continue.

    'n' is treated as abort (parser checkpoint has no separate 'no' branch
    distinct from abort in Phase 2).
    """
    while True:
        choice = Prompt.ask(
            rf"{prompt_label} \[Y]es / \[edit] / \[a]bort",
            default="Y",
            show_default=False,
        ).strip().lower()
        if choice in ("", "y", "yes"):
            return CheckpointAction.CONTINUE
        if choice in ("e", "edit"):
            return CheckpointAction.EDIT
        if choice in ("a", "abort", "n"):
            return CheckpointAction.ABORT
        print_warn(f"Unknown choice: {choice!r}")


def write_and_wait_checkpoint(
    prompt_label: str,
    *,
    allow_view: bool = False,
    allow_retailor: bool = False,
    allow_tighten: bool = False,
    allow_back: bool = False,
) -> CheckpointAction:
    """Long-form prompt for stages with multiple options.

    Always offers [c]/[e]/[a]; other actions opt-in.
    """
    options = ["c"]
    if allow_view: options.append("v")
    if allow_retailor: options.append("r")
    if allow_tighten: options.append("t")
    if allow_back: options.append("b")
    options.extend(["e", "a"])
    pretty = " / ".join(rf"\[{o}]" for o in options)
    while True:
        choice = Prompt.ask(
            f"{prompt_label}  {pretty}",
            default="c",
            show_default=False,
        ).strip().lower()
        if choice in ("", "c"):
            return CheckpointAction.CONTINUE
        if choice == "e":
            return CheckpointAction.EDIT
        if choice == "a":
            return CheckpointAction.ABORT
        if allow_view and choice == "v":
            return CheckpointAction.VIEW
        if allow_retailor and choice == "r":
            return CheckpointAction.RETAILOR
        if allow_tighten and choice == "t":
            return CheckpointAction.TIGHTEN
        if allow_back and choice == "b":
            return CheckpointAction.BACK
        print_warn(f"Unknown choice: {choice!r}")


def open_in_editor_blocking(path: Path) -> None:
    """Spawn $EDITOR on `path` and block until exit. Falls back to a press-Enter prompt."""
    argv = build_editor_argv(path)
    print_info(f"Opening {path} in your editor… ({' '.join(argv)})")
    rc = subprocess.run(argv, check=False).returncode
    if rc != 0:
        print_warn(f"Editor exited with code {rc}; press Enter when you're done editing.")
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass


def edit_and_revalidate(
    path: Path,
    *,
    validate: Callable[[str], None],
) -> bool:
    """Open editor, then re-run `validate(text)`. Returns True if valid.

    On invalid, prints the error and returns False so the caller can re-prompt.
    """
    open_in_editor_blocking(path)
    text = path.read_text(encoding="utf-8")
    try:
        validate(text)
        return True
    except Exception as e:
        print_error(f"Validation failed: {e}")
        return False
