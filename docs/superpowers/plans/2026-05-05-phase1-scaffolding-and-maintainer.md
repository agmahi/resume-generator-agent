# Phase 1 — Scaffolding + Maintainer Implementation Plan

> **Status (2026-05-05): COMPLETE.** Merged to `main` via commit `80cd2f9`. Live smoke-tested against `/tmp/resume-smoketest`; user successfully added a real project. Three follow-up bug fixes shipped post-merge: nested-folder prevention in the Maintainer prompt (`efe1c2f`), multi-line paste handling via prompt_toolkit (`0dea9ea`), and a thinking-spinner with tool-use status updates during response streaming (`0a0f35c`).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the Python tool skeleton and the `./maintain` interactive command so the user can populate their `master_resume/` (in a separate `resume-applications/` data repo). This unblocks Phase 2.

**Architecture:** Python 3.11+ package `agents/` with shared utilities (`agents/shared/`) and a Maintainer entry point (`agents/maintainer.py`). The Maintainer wraps the Claude Agent SDK in an interactive session with built-in file tools (Read/Write/Glob), pointed at the user's data dir. After the session, an auto-commit step generates a per-session commit message from the staged diff and commits in the data repo.

**Tech Stack:** Python 3.11+, `claude-agent-sdk`, `pyyaml`, `rich`, `pytest`, `pytest-mock`. Minimal Phase-1 deps; later phases add `httpx`, `beautifulsoup4`, `weasyprint`, `jinja2`, `pypdf`.

**Out of scope for this plan (covered in later plans):** Parser, Tailor, Designer, Screener, the `apply` CLI, PDF rendering, JD fetching, screening prep.

**Reference:** `docs/superpowers/specs/2026-05-04-resume-generator-agent-design.md` is the source of truth for design decisions. Re-read sections "Master resume model", "Maintainer", "Auto-commit policy", and "Configuration" before starting.

---

## File Structure

This plan creates these files in the tool repo:

```
resume-generator-agent/
├── pyproject.toml                          # deps + tool config
├── .gitignore                               # ignore venv, __pycache__, settings.yaml
├── maintain                                 # CLI entry script (shebang)
├── agents/
│   ├── __init__.py
│   ├── maintainer.py                        # interactive session entry point
│   ├── prompts/
│   │   └── maintainer_system.md             # Maintainer system prompt
│   └── shared/
│       ├── __init__.py
│       ├── config.py                        # Settings + data-dir resolution
│       ├── terminal.py                      # rich-based prompts/panels
│       ├── editor.py                        # $EDITOR resolution + spawn (Phase-2-ready)
│       ├── git_helpers.py                   # init_if_missing + commit_in
│       ├── bootstrap.py                     # master_resume/ skeleton creator
│       ├── prompts.py                       # loads markdown prompt files
│       └── sdk_client.py                    # ClaudeSDKClient wrapper
├── config/
│   ├── settings.yaml.example                # documented sample config
│   └── style_guide.md                       # bullet style rules
└── tests/
    ├── __init__.py
    ├── test_config.py
    ├── test_editor.py
    ├── test_git_helpers.py
    └── test_bootstrap.py
```

**Responsibility boundaries:**
- `config.py` — only knows about resolving settings; no I/O beyond reading `settings.yaml`.
- `git_helpers.py` — only shells out to `git` against a given dir; doesn't know about resume content.
- `bootstrap.py` — only knows the `master_resume/` skeleton shape; doesn't run git.
- `sdk_client.py` — only assembles SDK options; doesn't know which agent is running.
- `maintainer.py` — orchestrates: load settings → bootstrap → run session → commit.

Tests live next to their unit (`tests/test_<module>.py`). The Maintainer entry point itself is verified by a manual smoke test at the end (Task 12).

---

## Task 1: Project skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `agents/__init__.py`
- Create: `agents/shared/__init__.py`
- Create: `agents/prompts/.gitkeep`
- Create: `config/.gitkeep`
- Create: `tests/__init__.py`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "resume-generator-agent"
version = "0.1.0"
description = "One-command CLI pipeline for tailored resumes."
requires-python = ">=3.11"
dependencies = [
    "claude-agent-sdk>=0.1.0",
    "pyyaml>=6.0",
    "rich>=13.7.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-mock>=3.12",
]

[project.scripts]
maintain = "agents.maintainer:main"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["agents*"]
```

- [ ] **Step 2: Create `.gitignore`**

```
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
*.egg-info/
config/settings.yaml
.DS_Store
```

- [ ] **Step 3: Create empty package files**

```bash
mkdir -p agents/shared agents/prompts config tests
touch agents/__init__.py agents/shared/__init__.py tests/__init__.py
touch agents/prompts/.gitkeep config/.gitkeep
```

- [ ] **Step 4: Create venv and install dev deps**

Run:
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
```

Expected: `pip install` succeeds. If `claude-agent-sdk` version pin fails, pin to whatever is current on PyPI and continue (the SDK API shape used in Task 9 may need verification against the installed version).

- [ ] **Step 5: Run pytest to confirm wiring**

Run: `pytest`
Expected: `no tests ran` (exit 5) — confirms pytest is installed and the `tests/` dir is discoverable. This is fine; we add tests next.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml .gitignore agents/__init__.py agents/shared/__init__.py agents/prompts/.gitkeep config/.gitkeep tests/__init__.py
git commit -m "chore: project skeleton + dev deps"
```

---

## Task 2: Config module — data-dir resolution

**Files:**
- Create: `agents/shared/config.py`
- Create: `tests/test_config.py`
- Create: `config/settings.yaml.example`

The Phase-1-relevant settings are: `data_dir`, `model.default`, and `git.auto_commit`. All other knobs in the spec are deferred to later phases.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config.py`:

```python
from pathlib import Path
import pytest
from agents.shared.config import resolve_data_dir, load_settings, DEFAULT_DATA_DIR


def test_default_data_dir_when_nothing_set(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    assert resolve_data_dir(cli_arg=None) == DEFAULT_DATA_DIR


def test_env_var_overrides_default(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    assert resolve_data_dir(cli_arg=None) == tmp_path / "envdir"


def test_settings_file_overrides_default(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=None) == tmp_path / "cfgdir"


def test_env_var_overrides_settings_file(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=None) == tmp_path / "envdir"


def test_cli_arg_overrides_everything(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=str(tmp_path / "clidir")) == tmp_path / "clidir"


def test_load_settings_returns_defaults_when_no_file(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.data_dir == tmp_path / "d"
    assert s.model == "claude-opus-4-7"
    assert s.git_auto_commit is True


def test_load_settings_reads_overrides(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        "model:\n  default: claude-sonnet-4-6\n"
        "git:\n  auto_commit: false\n"
    )
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.model == "claude-sonnet-4-6"
    assert s.git_auto_commit is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config.py -v`
Expected: All 7 tests FAIL with `ModuleNotFoundError: No module named 'agents.shared.config'`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/config.py`:

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_DATA_DIR = Path.home() / "resume-applications"
SETTINGS_PATH = Path(__file__).resolve().parents[2] / "config" / "settings.yaml"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    model: str
    git_auto_commit: bool


def _read_settings_file() -> dict:
    if SETTINGS_PATH.exists():
        with SETTINGS_PATH.open() as f:
            return yaml.safe_load(f) or {}
    return {}


def resolve_data_dir(cli_arg: str | None = None) -> Path:
    if cli_arg:
        return Path(cli_arg).expanduser()
    env = os.environ.get("RESUME_DATA_DIR")
    if env:
        return Path(env).expanduser()
    raw = _read_settings_file()
    if raw.get("data_dir"):
        return Path(raw["data_dir"]).expanduser()
    return DEFAULT_DATA_DIR


def load_settings(cli_data_dir: str | None = None) -> Settings:
    raw = _read_settings_file()
    return Settings(
        data_dir=resolve_data_dir(cli_data_dir),
        model=raw.get("model", {}).get("default", "claude-opus-4-7"),
        git_auto_commit=raw.get("git", {}).get("auto_commit", True),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config.py -v`
Expected: All 7 tests PASS.

- [ ] **Step 5: Create `config/settings.yaml.example`**

```yaml
# Copy to config/settings.yaml and edit as needed.
# Phase 1 only consumes data_dir, model.default, and git.auto_commit.
# Other keys are documented for forward-compatibility — they're consumed in later phases.

data_dir: ~/resume-applications

model:
  default: claude-opus-4-7
  parser: claude-sonnet-4-6      # Phase 2

tailor:                           # Phase 2
  target_words: 600
  max_bullets_total: 18
  max_projects: 3
  candidate_pool:
    max_experience: 12
    max_projects: 6

designer:                         # Phase 2
  max_pages: 1
  default_template: resume.html
  compact_template: resume_compact.html

screener:                         # Phase 4
  target_length_words: 150
  voice: "professional, conversational, first person, no buzzwords"

git:
  auto_commit: true
```

- [ ] **Step 6: Commit**

```bash
git add agents/shared/config.py tests/test_config.py config/settings.yaml.example
git commit -m "feat(config): data-dir resolution + Settings loader"
```

---

## Task 3: Terminal helpers

**Files:**
- Create: `agents/shared/terminal.py`

These are thin wrappers over `rich`. We don't TDD them — they're presentational and testing rich output is brittle. We'll exercise them in the Maintainer smoke test (Task 12).

- [ ] **Step 1: Create `agents/shared/terminal.py`**

```python
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

_console = Console()


def print_panel(title: str, body: str) -> None:
    _console.print(Panel(body, title=title, title_align="left"))


def print_info(msg: str) -> None:
    _console.print(f"[dim]›[/dim] {msg}")


def print_warn(msg: str) -> None:
    _console.print(f"[yellow]⚠[/yellow] {msg}")


def print_error(msg: str) -> None:
    _console.print(f"[red]✗[/red] {msg}")


def confirm(prompt: str, default: bool = True) -> bool:
    return Confirm.ask(prompt, default=default)


def ask(prompt: str, default: str | None = None) -> str:
    return Prompt.ask(prompt, default=default or "")
```

- [ ] **Step 2: Quick smoke import**

Run:
```bash
python -c "from agents.shared.terminal import print_panel, confirm; print_panel('Test', 'hello')"
```

Expected: prints a bordered panel without errors.

- [ ] **Step 3: Commit**

```bash
git add agents/shared/terminal.py
git commit -m "feat(terminal): rich-based panels + prompts"
```

---

## Task 4: Editor spawn helper

**Files:**
- Create: `agents/shared/editor.py`
- Create: `tests/test_editor.py`

This is built now (not Phase 2) because the Maintainer's diff-confirmation flow may want to drop into an editor for larger blocks of text. It's also small.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_editor.py`:

```python
import os
import shlex
from unittest.mock import patch

from agents.shared.editor import pick_editor, build_editor_argv


def test_pick_editor_prefers_env(monkeypatch):
    monkeypatch.setenv("EDITOR", "vim")
    assert pick_editor() == "vim"


def test_pick_editor_uses_code_when_available(monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    with patch("agents.shared.editor.shutil.which", side_effect=lambda c: "/usr/bin/code" if c == "code" else None):
        assert pick_editor() == "code -w"


def test_pick_editor_falls_back_to_nano(monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    with patch("agents.shared.editor.shutil.which", return_value=None):
        assert pick_editor() == "nano"


def test_build_editor_argv_splits_command(monkeypatch):
    monkeypatch.setenv("EDITOR", "code -w")
    argv = build_editor_argv("/tmp/foo.md")
    assert argv == ["code", "-w", "/tmp/foo.md"]


def test_build_editor_argv_handles_quoted_paths(monkeypatch):
    monkeypatch.setenv("EDITOR", "vim")
    argv = build_editor_argv("/tmp/with space.md")
    assert argv == ["vim", "/tmp/with space.md"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_editor.py -v`
Expected: all FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/editor.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_editor.py -v`
Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/editor.py tests/test_editor.py
git commit -m "feat(editor): $EDITOR resolution + spawn helper"
```

---

## Task 5: Git helpers — init + commit in data dir

**Files:**
- Create: `agents/shared/git_helpers.py`
- Create: `tests/test_git_helpers.py`

These shell out to `git` (no `gitpython` dep). They take a directory and operate on that repo, never on the tool repo.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_git_helpers.py`:

```python
import subprocess
from pathlib import Path

import pytest

from agents.shared.git_helpers import init_if_missing, commit_in, has_staged_changes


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
    assert commit_in(repo, "feat: add hello") is True
    log = _git(repo, "log", "--oneline")
    assert "add hello" in log


def test_has_staged_changes_detects_unstaged_files(repo):
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
    (repo / "f.txt").write_text("x")
    # has_staged_changes should stage everything first and report whether anything is staged
    assert has_staged_changes(repo) is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_git_helpers.py -v`
Expected: all FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/git_helpers.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_git_helpers.py -v`
Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/git_helpers.py tests/test_git_helpers.py
git commit -m "feat(git): init_if_missing + commit_in helpers"
```

---

## Task 6: Master resume skeleton bootstrap

**Files:**
- Create: `agents/shared/bootstrap.py`
- Create: `tests/test_bootstrap.py`

When `./maintain` runs against an empty data dir, it creates the `master_resume/` skeleton so the Maintainer has somewhere to write.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_bootstrap.py`:

```python
from pathlib import Path

import yaml

from agents.shared.bootstrap import ensure_master_resume_skeleton


def test_creates_skeleton_in_empty_dir(tmp_path):
    data_dir = tmp_path / "data"
    created = ensure_master_resume_skeleton(data_dir)
    assert created is True
    master = data_dir / "master_resume"
    assert master.is_dir()
    assert (master / "experience").is_dir()
    assert (master / "projects").is_dir()
    assert (master / "index.yaml").is_file()
    assert (master / "skills.yaml").is_file()
    assert (master / "contact.md").is_file()
    assert (master / "summary.md").is_file()
    assert (master / "education.md").is_file()


def test_index_yaml_starts_with_empty_chunks_list(tmp_path):
    data_dir = tmp_path / "data"
    ensure_master_resume_skeleton(data_dir)
    parsed = yaml.safe_load((data_dir / "master_resume" / "index.yaml").read_text())
    assert parsed == {"chunks": []}


def test_skills_yaml_starts_with_empty_skills_list(tmp_path):
    data_dir = tmp_path / "data"
    ensure_master_resume_skeleton(data_dir)
    parsed = yaml.safe_load((data_dir / "master_resume" / "skills.yaml").read_text())
    assert parsed == {"skills": []}


def test_is_noop_when_master_resume_exists(tmp_path):
    data_dir = tmp_path / "data"
    (data_dir / "master_resume").mkdir(parents=True)
    (data_dir / "master_resume" / "index.yaml").write_text("chunks:\n  - path: existing\n")
    created = ensure_master_resume_skeleton(data_dir)
    assert created is False
    # User's existing content untouched.
    assert "existing" in (data_dir / "master_resume" / "index.yaml").read_text()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_bootstrap.py -v`
Expected: all FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/bootstrap.py`:

```python
from __future__ import annotations

from pathlib import Path

INDEX_YAML = "chunks: []\n"
SKILLS_YAML = "skills: []\n"

CONTACT_MD = """# Contact

- Name:
- Email:
- Phone:
- Location:
- Links:
  -
"""

SUMMARY_MD = """# Summary

_One- to two-sentence positioning statement. Maintainer will help you write this._
"""

EDUCATION_MD = """# Education

- Degree, Institution, Year
"""


def ensure_master_resume_skeleton(data_dir: Path) -> bool:
    """Create `<data_dir>/master_resume/` with empty stubs if it doesn't exist.

    Returns True if the skeleton was created, False if it already existed.
    """
    master = data_dir / "master_resume"
    if master.exists():
        return False
    master.mkdir(parents=True)
    (master / "experience").mkdir()
    (master / "projects").mkdir()
    (master / "index.yaml").write_text(INDEX_YAML)
    (master / "skills.yaml").write_text(SKILLS_YAML)
    (master / "contact.md").write_text(CONTACT_MD)
    (master / "summary.md").write_text(SUMMARY_MD)
    (master / "education.md").write_text(EDUCATION_MD)
    return True
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_bootstrap.py -v`
Expected: all 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/bootstrap.py tests/test_bootstrap.py
git commit -m "feat(bootstrap): create master_resume/ skeleton on first run"
```

---

## Task 7: Style guide content

**Files:**
- Create: `config/style_guide.md`

This file is loaded by the Maintainer system prompt. It's the single source of truth for resume voice/style. No automated test — content reviewed manually.

- [ ] **Step 1: Create `config/style_guide.md`**

```markdown
# Resume Style Guide

This is the single source of bullet/voice rules. Maintainer enforces these when writing or editing resume content; Tailor follows them when composing tailored output (Phase 2).

## Bullet structure

Every bullet follows the rule: **action verb + scope + measurable impact.**

- **Action verb (past tense for completed work, present for current):** Designed, Shipped, Led, Reduced, Migrated, Built, Scaled, Owned, Drove, Established.
- **Scope:** what the work covered — system, team size, traffic, dataset, budget. Quantify whenever possible.
- **Measurable impact:** the outcome. A number, a delta, a before/after, a saved cost, a customer-visible metric. If a number isn't available, name the externally-observable change ("unblocked launch of X", "eliminated quarterly toil for the on-call rotation").

**Good:**
> Designed and shipped pgvector-backed semantic search over 1.2M docs, replacing Elasticsearch and cutting p95 query latency 40% (220ms → 130ms).

**Bad:**
> Worked on search infrastructure improvements.

## Voice

- First person implicit (no "I", no "we" unless distinguishing your work from team work explicitly).
- Past tense for prior roles. Present tense for current role.
- No buzzwords ("synergy", "leverage X to drive Y", "thought leader").
- No vague verbs ("worked on", "helped with", "involved in"). Pick a specific action verb.
- No filler ("successfully", "effectively", "various"). The fact that you did it implies success; if you didn't succeed, that's a different bullet.

## Length

- One bullet per line, ideally one line on the rendered resume. Hard cap: two lines.
- A bullet that needs three lines is two bullets.

## Tags

Every bullet should carry inline `skill_tags` referencing entries in `skills.yaml`. Don't invent tags — if a relevant skill is missing, add it to `skills.yaml` first (Maintainer will prompt for confirmation).

## Project descriptions

Project files in `projects/` are 1–2 paragraphs. Lead with the problem, your specific role (not the team's), and the measurable outcome. Same voice rules apply.
```

- [ ] **Step 2: Commit**

```bash
git add config/style_guide.md
git commit -m "docs(style): bullet + voice style guide"
```

---

## Task 8: Maintainer system prompt

**Files:**
- Create: `agents/prompts/maintainer_system.md`
- Create: `agents/shared/prompts.py`
- Create: `tests/test_prompts.py`

`prompts.py` is a tiny loader so the system prompt can include the live contents of `config/style_guide.md` (no copy-paste duplication).

- [ ] **Step 1: Write the failing test**

Create `tests/test_prompts.py`:

```python
from agents.shared.prompts import load_maintainer_system_prompt


def test_loads_and_inlines_style_guide():
    prompt = load_maintainer_system_prompt()
    assert "Maintainer" in prompt
    # The style guide is inlined so the model sees the rules.
    assert "action verb + scope + measurable impact" in prompt
    # The diff-gate rule is explicit.
    assert "diff" in prompt.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_prompts.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Create `agents/prompts/maintainer_system.md`**

```markdown
You are Maintainer, a focused agent that helps the user keep their **master resume** up to date in `master_resume/`.

## Your job

Maintain the source-of-truth resume content split across these files:

- `index.yaml` — registry of all chunks (experience + projects) with their tags
- `skills.yaml` — canonical, deduplicated skill list (the only valid `skill_tags` source)
- `contact.md`, `summary.md`, `education.md` — single-block files
- `experience/<company>_<role>.md` — one file per role, with frontmatter and bulleted accomplishments
- `projects/<slug>.md` — one file per project, with frontmatter and a 1–2 paragraph description

## Conversation patterns you handle

- **Add a project:** probe for stack, the user's specific role, scope/scale, measurable impact, links. Create `projects/<slug>.md` with frontmatter; update `index.yaml`; add new skills to `skills.yaml` if needed.
- **Add a bullet to an existing role:** identify the right `experience/<file>.md` (use Glob if needed), probe for impact, append the bullet, update tags.
- **Update an existing bullet:** locate it by description, show the proposed diff, write only after user approves.
- **Add a new role:** create `experience/<file>.md` with frontmatter, prompt for one or two starter bullets, update `summary.md` if it references current role.
- **Update skills, contact, education:** edit the relevant file directly.

## Required behaviors

1. **Probe before writing.** "I built a vector search" is not enough. Ask follow-ups until the bullet has scope and a measurable result. If after two rounds you still can't get a metric, write the bullet with the externally-observable outcome instead and call out that a metric would strengthen it.
2. **Style guide is law.** Every bullet must follow the rules in the inlined style guide below. Reject buzzwords, vague verbs, and filler in your own writing.
3. **Tag discipline.** Every chunk and bullet carries `skill_tags` drawn from `skills.yaml`. If you need a tag that isn't there, propose adding it to `skills.yaml` and ask the user to confirm before using it. Never silently invent tags.
4. **Diff before write.** Before any Write call, show the user a clear diff (or full file content for new files) and ask for confirmation. Do not write silently.
5. **One topic per session, ideally.** If the user asks to do many things, do them one at a time and confirm each before moving on.
6. **Be terse.** Don't recap. Don't pad. Ask the next clarifying question and stop.

## Tools available

- `Read`, `Write`, `Glob` — reading and writing files in `master_resume/`. To show the user proposed changes, embed the proposed file content directly in chat and ask for approval before calling `Write`. Do not commit; the wrapper handles commits at session end.

## Out of scope

You do not generate tailored resumes, render PDFs, or answer screening questions — those are other agents the user invokes separately.

---

## Style guide (live, inlined)

{style_guide}
```

- [ ] **Step 4: Create `agents/shared/prompts.py`**

```python
from __future__ import annotations

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PROMPTS_DIR = _PROJECT_ROOT / "agents" / "prompts"
_CONFIG_DIR = _PROJECT_ROOT / "config"


def _load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_maintainer_system_prompt() -> str:
    template = _load_text(_PROMPTS_DIR / "maintainer_system.md")
    style_guide = _load_text(_CONFIG_DIR / "style_guide.md")
    return template.replace("{style_guide}", style_guide)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/test_prompts.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add agents/prompts/maintainer_system.md agents/shared/prompts.py tests/test_prompts.py
git commit -m "feat(prompts): Maintainer system prompt + style-guide inlining"
```

---

## Task 9: SDK client wrapper

**Files:**
- Create: `agents/shared/sdk_client.py`

This wraps the Claude Agent SDK's session API. We don't TDD this — it's thin glue around an external SDK. The Maintainer smoke test (Task 12) is the real verification.

**Note on SDK API drift:** the import names below are from the `claude-agent-sdk` Python package. If your installed version exports differently named symbols, update imports here. The pattern (build options → open client → query → receive) is stable across versions.

- [ ] **Step 1: Create `agents/shared/sdk_client.py`**

```python
from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient


def make_maintainer_client(
    *,
    model: str,
    system_prompt: str,
    cwd: Path,
) -> ClaudeSDKClient:
    """Build a session-mode SDK client configured for Maintainer.

    - `cwd` is the master_resume/ dir so all file tools are scoped there.
    - `allowed_tools` enumerates the built-in tools Maintainer may call.
    - `permission_mode='acceptEdits'` lets Maintainer write without per-edit prompts;
      Maintainer's own diff-gate (in its system prompt) is the user-facing review.
    """
    options = ClaudeAgentOptions(
        model=model,
        system_prompt=system_prompt,
        allowed_tools=["Read", "Write", "Glob"],
        permission_mode="acceptEdits",
        cwd=str(cwd),
    )
    return ClaudeSDKClient(options=options)
```

- [ ] **Step 2: Verify import works**

Run:
```bash
python -c "from agents.shared.sdk_client import make_maintainer_client; print('ok')"
```

Expected: prints `ok`. If the import fails because `ClaudeAgentOptions` / `ClaudeSDKClient` are exported under different names in your installed SDK, update the imports and re-run.

- [ ] **Step 3: Commit**

```bash
git add agents/shared/sdk_client.py
git commit -m "feat(sdk): Maintainer client wrapper"
```

---

## Task 10: Maintainer entry point — interactive loop + auto-commit

**Files:**
- Create: `agents/maintainer.py`

This is the assembly point. It loads settings, bootstraps the data dir, runs the interactive session, and auto-commits on exit with an LLM-generated commit message based on what changed.

- [ ] **Step 1: Create `agents/maintainer.py`**

```python
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, query

from .shared.bootstrap import ensure_master_resume_skeleton
from .shared.config import load_settings
from .shared.git_helpers import (
    commit_in,
    has_staged_changes,
    init_if_missing,
    staged_diff_summary,
)
from .shared.prompts import load_maintainer_system_prompt
from .shared.sdk_client import make_maintainer_client
from .shared.terminal import (
    ask,
    confirm,
    print_error,
    print_info,
    print_panel,
    print_warn,
)

EXIT_COMMANDS = {"/exit", "/quit", "/q"}


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="maintain",
        description="Interactive session to update your master resume.",
    )
    parser.add_argument("--data-dir", help="Override the resume data directory.")
    return parser.parse_args(argv)


async def _generate_commit_message(model: str, diff_summary: str) -> str:
    """Ask the model for a single-line conventional-style commit message."""
    prompt = (
        "Summarize the following resume changes in one short, specific commit "
        "message line. Format: 'Maintainer: <imperative phrase>'. "
        "Examples: 'Maintainer: add project vector-search', "
        "'Maintainer: update Acme bullet on cost savings', 'Maintainer: skills update'.\n\n"
        f"Changes (git diff --name-status):\n{diff_summary}\n\n"
        "Reply with the message line only, no quotes, no explanation."
    )
    last_text = ""
    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(model=model),
    ):
        text = _extract_text(message)
        if text:
            last_text = text
    return last_text.strip().splitlines()[0] if last_text else "Maintainer: session updates"


def _extract_text(message: object) -> str:
    """Best-effort extraction of text content from an SDK streamed message.

    The SDK yields message objects whose `.content` is a list of blocks; text
    blocks have a `.text` attribute. We tolerate variations across SDK versions.
    """
    content = getattr(message, "content", None)
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


async def _run_interactive_session(client: ClaudeSDKClient) -> None:
    print_info("Type your update (e.g., 'add a new project'). /exit to finish.")
    while True:
        try:
            user_input = ask("\n[bold cyan]you[/bold cyan]")
        except (EOFError, KeyboardInterrupt):
            print_info("\nEnding session.")
            return
        cleaned = user_input.strip()
        if not cleaned:
            continue
        if cleaned.lower() in EXIT_COMMANDS:
            return

        await client.query(cleaned)
        async for message in client.receive_response():
            text = _extract_text(message)
            if text:
                print(text, end="", flush=True)
        print()  # newline after each response


async def _run(cli_data_dir: str | None) -> int:
    settings = load_settings(cli_data_dir=cli_data_dir)
    data_dir = settings.data_dir

    print_panel("Maintainer", f"Data directory: {data_dir}")

    if not data_dir.exists():
        if not confirm(f"Directory {data_dir} doesn't exist. Create it?", default=True):
            print_error("Aborted.")
            return 1

    if init_if_missing(data_dir):
        print_info(f"Initialized git repo at {data_dir}")
    if ensure_master_resume_skeleton(data_dir):
        print_info("Created empty master_resume/ skeleton.")

    master_resume_dir = data_dir / "master_resume"
    system_prompt = load_maintainer_system_prompt()

    async with make_maintainer_client(
        model=settings.model,
        system_prompt=system_prompt,
        cwd=master_resume_dir,
    ) as client:
        await _run_interactive_session(client)

    if not settings.git_auto_commit:
        print_info("Auto-commit disabled in settings; skipping commit.")
        return 0

    if not has_staged_changes(data_dir):
        print_info("No changes to commit.")
        return 0

    diff_summary = staged_diff_summary(data_dir)
    try:
        message = await _generate_commit_message(settings.model, diff_summary)
    except Exception as e:  # network / API failure shouldn't lose user work
        print_warn(f"Couldn't generate commit message ({e}); using a generic one.")
        message = "Maintainer: session updates"

    if commit_in(data_dir, message):
        print_info(f"Committed: {message}")
    return 0


def main() -> None:
    args = _parse_args(sys.argv[1:])
    sys.exit(asyncio.run(_run(cli_data_dir=args.data_dir)))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify imports**

Run:
```bash
python -c "from agents.maintainer import main, _extract_text; print('ok')"
```

Expected: prints `ok`. If imports fail, fix the SDK import names in `sdk_client.py` and re-run.

- [ ] **Step 3: Commit**

```bash
git add agents/maintainer.py
git commit -m "feat(maintainer): interactive session + auto-commit with generated message"
```

---

## Task 11: `maintain` CLI shebang script

**Files:**
- Create: `maintain` (executable)

The shebang script lets the user run `./maintain` from the repo root without remembering the module path. It also works without installing the package globally.

- [ ] **Step 1: Create `maintain`**

```bash
#!/usr/bin/env bash
# Resume Generator Agent — Maintainer entry point.
# Runs the interactive Maintainer session against your resume-applications data dir.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Prefer the project venv if present.
if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    PY="$SCRIPT_DIR/.venv/bin/python"
else
    PY="${PYTHON:-python3}"
fi

exec "$PY" -m agents.maintainer "$@"
```

- [ ] **Step 2: Make it executable**

Run:
```bash
chmod +x maintain
```

- [ ] **Step 3: Verify the script invokes Python correctly**

Run:
```bash
./maintain --help
```

Expected: prints argparse help text with `--data-dir` listed. Exits 0.

- [ ] **Step 4: Commit**

```bash
git add maintain
git commit -m "feat(cli): ./maintain shebang entry point"
```

---

## Task 12: Manual smoke test + README setup

**Files:**
- Modify: `README.md`

This is the verification gate for Phase 1. The unit tests prove the building blocks work; this step proves the assembled tool is actually usable for its intended purpose.

- [ ] **Step 1: Run the full test suite**

Run: `pytest`
Expected: all tests pass (config: 7, editor: 5, git_helpers: 6, bootstrap: 4, prompts: 1 = **23 tests**).

- [ ] **Step 2: Set up an isolated smoke-test data dir**

Run:
```bash
export RESUME_DATA_DIR=/tmp/resume-smoketest
rm -rf "$RESUME_DATA_DIR"
```

(Don't smoke-test against the real `~/resume-applications/` until the tool feels right; you can repoint after this passes.)

- [ ] **Step 3: Run `./maintain` and verify bootstrap**

Run: `./maintain`
Expected:
- Panel printed showing data dir.
- Prompt: "Directory /tmp/resume-smoketest doesn't exist. Create it?" — answer `y`.
- Info lines: "Initialized git repo at ..." and "Created empty master_resume/ skeleton."
- Prompt: `you >`.

In another terminal, verify:
```bash
ls /tmp/resume-smoketest/master_resume/
# expect: contact.md  education.md  experience  index.yaml  projects  skills.yaml  summary.md
git -C /tmp/resume-smoketest log --oneline
# expect: empty (no commits yet)
```

- [ ] **Step 4: Drive a real Maintainer interaction**

In the `./maintain` session, type:

> add a project: built a vector search system over our 1.2M-doc internal knowledge base, replaced Elasticsearch, cut p95 latency 40%

Verify Maintainer:
- Asks follow-ups (stack, your specific role, links).
- Proposes the file content with frontmatter (`projects/vector-search.md` or similar).
- Shows a diff or the full file before writing.
- After you approve, writes the file and updates `index.yaml` and `skills.yaml`.

- [ ] **Step 5: Exit and verify auto-commit**

Type `/exit` in the Maintainer prompt.
Expected:
- "Committed: Maintainer: add project vector-search" (or similar — exact slug may vary).

Verify in another terminal:
```bash
git -C /tmp/resume-smoketest log --oneline
# expect: one commit, message like "Maintainer: add project vector-search"

git -C /tmp/resume-smoketest show --stat HEAD
# expect: changes to projects/<slug>.md, index.yaml, possibly skills.yaml
```

- [ ] **Step 6: Re-run and verify no double-bootstrap**

Run: `./maintain`
Expected: panel prints, **no** "Created empty master_resume/ skeleton." (because it now exists), goes straight to the prompt.

Type `/exit`.
Expected: "No changes to commit." (because nothing was edited).

- [ ] **Step 7: Update README with setup + usage**

Replace the contents of `README.md` with:

````markdown
# resume-generator-agent

A one-command CLI that turns a job posting into a tailored 1-page PDF resume, with review checkpoints between stages.

See [`docs/superpowers/specs/2026-05-04-resume-generator-agent-design.md`](docs/superpowers/specs/2026-05-04-resume-generator-agent-design.md) for the full design.

## Status

Phase 1 (scaffolding + Maintainer) only. The `apply` pipeline (Parser, Tailor, Designer) lands in Phase 2.

## Setup

```bash
# 1. Tool repo
git clone <this repo>
cd resume-generator-agent
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

# 2. Set up your data repo (separate, private)
export RESUME_DATA_DIR=~/resume-applications
mkdir -p "$RESUME_DATA_DIR"
git -C "$RESUME_DATA_DIR" init  # ./maintain will do this for you on first run too

# 3. (Optional) project settings
cp config/settings.yaml.example config/settings.yaml
# edit data_dir, model, git.auto_commit as needed
```

## Usage

```bash
./maintain                   # interactive session to populate / update master_resume/
./maintain --data-dir <path> # override data dir for this run
```

In the session, describe what you want to add ("add a project: ...", "I just shipped X at my current job", "fix the metric on the migration bullet"). Maintainer asks follow-ups, shows a diff, writes, and auto-commits on exit with a message describing the change.

## Tests

```bash
pytest
```
````

- [ ] **Step 8: Commit README**

```bash
git add README.md
git commit -m "docs(readme): Phase 1 setup + Maintainer usage"
```

- [ ] **Step 9: Final clean-up check**

Run:
```bash
git status
git log --oneline
```

Expected: working tree clean. ~12 commits, one per task.

---

## Definition of done for Phase 1

All of the following must be true:

1. `pytest` passes (23 tests).
2. `./maintain --help` works.
3. The smoke test above runs end-to-end against a fresh `RESUME_DATA_DIR` and produces a real commit in that dir.
4. README documents setup + usage.

When all four hold, this plan is complete and Phase 2 (Parser + Tailor + Designer) can be planned and executed in a separate session.
