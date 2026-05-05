from __future__ import annotations

import subprocess
from pathlib import Path


def init_if_missing(repo_dir: Path) -> bool:
    """Create the directory and `git init` it if no .git is present.

    Returns True if a new repo was initialized.
    """
    repo_dir.mkdir(parents=True, exist_ok=True)
    if (repo_dir / ".git").exists():
        return False
    subprocess.run(["git", "-C", str(repo_dir), "init", "-q"], check=True)
    return True


def has_staged_changes(repo_dir: Path) -> bool:
    """Stage all working-tree changes, then report whether anything is staged."""
    subprocess.run(["git", "-C", str(repo_dir), "add", "-A"], check=True)
    diff = subprocess.run(
        ["git", "-C", str(repo_dir), "diff", "--cached", "--quiet"],
    )
    return diff.returncode != 0


def commit_in(repo_dir: Path, message: str) -> bool:
    """Stage all changes and commit with `message`. Returns True if a commit was made."""
    if not has_staged_changes(repo_dir):
        return False
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-q", "-m", message],
        check=True,
    )
    return True


def staged_diff_summary(repo_dir: Path) -> str:
    """Return `git diff --cached --name-status` output (used to generate commit messages)."""
    return subprocess.check_output(
        ["git", "-C", str(repo_dir), "diff", "--cached", "--name-status"],
        text=True,
    ).strip()
