import subprocess
from pathlib import Path

import pytest

from agents.shared.git_helpers import init_if_missing, commit_in, has_staged_changes, stage_all


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return tmp_path / "data"


def test_init_if_missing_initializes_new_repo(repo):
    repo.mkdir()
    assert init_if_missing(repo) is True
    assert (repo / ".git").exists()


def test_init_if_missing_is_noop_for_existing_repo(repo):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    assert init_if_missing(repo) is False


def test_init_if_missing_creates_dir_if_absent(repo):
    assert init_if_missing(repo) is True
    assert (repo / ".git").exists()


def test_commit_in_returns_false_when_no_changes(repo, monkeypatch):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    assert commit_in(repo, "no-op") is False


def test_commit_in_commits_changes(repo):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    (repo / "hello.txt").write_text("hi")
    stage_all(repo)
    assert commit_in(repo, "feat: add hello") is True
    log = _git(repo, "log", "--oneline")
    assert "add hello" in log


def test_has_staged_changes_false_when_nothing_staged(repo):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    (repo / "f.txt").write_text("x")
    # File written but not staged — has_staged_changes must NOT auto-stage.
    assert has_staged_changes(repo) is False


def test_stage_all_then_has_staged_changes_true(repo):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    (repo / "f.txt").write_text("x")
    stage_all(repo)
    assert has_staged_changes(repo) is True
