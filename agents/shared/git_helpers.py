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


def stage_all(repo_dir: Path) -> None:
    """Stage every working-tree change in the repo."""
    subprocess.run(["git", "-C", str(repo_dir), "add", "-A"], check=True)


def has_staged_changes(repo_dir: Path) -> bool:
    """Return True if anything is currently staged. Does NOT stage anything."""
    diff = subprocess.run(
        ["git", "-C", str(repo_dir), "diff", "--cached", "--quiet"],
    )
    return diff.returncode != 0


def commit_in(repo_dir: Path, message: str) -> bool:
    """Commit currently-staged changes with `message`. Returns True if a commit was made.

    Caller is responsible for staging beforehand (see `stage_all`).
    """
    if not has_staged_changes(repo_dir):
        return False
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-q", "-m", message],
        check=True,
    )
    return True


def staged_diff_summary(repo_dir: Path) -> str:
    """Return `git diff --cached --name-status` output."""
    return subprocess.check_output(
        ["git", "-C", str(repo_dir), "diff", "--cached", "--name-status"],
        text=True,
    ).strip()
