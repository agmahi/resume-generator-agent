# Phase 2 — Parser + Tailor + Designer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the end-to-end `./apply <url-or-file>` pipeline (Parser → Tailor → Designer) so the user can apply to a real job and produce a tailored 1-page PDF, with review checkpoints between stages.

**Architecture:** Three new agent modules wired by a sequential orchestrator. Parser fetches+extracts JD into `parsed.json` (Sonnet 4.6). Tailor runs a deterministic tag-overlap pre-filter then composes a strict-format markdown resume (Opus 4.7) with title-morph (`alt_titles`) and summary-lead rewrite. Designer is no-LLM: hand-written strict markdown parser → typed `Resume` → Jinja → WeasyPrint → page-count + overflow handling. Per-stage auto-commit in the data dir.

**Tech Stack:** Python 3.11+, `claude-agent-sdk`, `httpx`, `beautifulsoup4`, `weasyprint`, `pypdf`, `jinja2`, `pyyaml`, `rich`, `prompt_toolkit`, `pytest`, `pytest-mock`. System deps: `cairo`, `pango`, `gdk-pixbuf`, `libffi` (macOS: `brew install`).

**Out of scope for this plan (deferred to Phase 3+):** resume-from-stage detection, `--restart`, `--abort-clean`, an explicit `[r] re-render` keyboard shortcut for Designer (Phase 2 already auto-re-renders on `[e]` save), candidate-pool resizing on re-tailor feedback, Screener (`./apply screen`), research pass.

**Reference:** `docs/superpowers/specs/2026-05-07-phase-2-design.md` is the source of truth. Re-read sections "Master resume schema", "Parser", "Tailor", "Designer", "Orchestration", "Configuration" before starting. Builds on `2026-05-04-resume-generator-agent-design.md` (the parent design).

---

## File Structure

This plan creates and modifies files in the tool repo:

```
resume-generator-agent/
├── pyproject.toml                              # MODIFY — add Phase 2 deps
├── apply                                        # CREATE — CLI entry shebang
├── agents/
│   ├── apply.py                                 # CREATE — orchestrator
│   ├── parser.py                                # CREATE — Parser stage
│   ├── tailor.py                                # CREATE — Tailor stage
│   ├── designer.py                              # CREATE — Designer stage
│   ├── prompts/
│   │   ├── maintainer_system.md                 # MODIFY — add alt_titles probe
│   │   ├── parser_system.md                     # CREATE
│   │   └── tailor_system.md                     # CREATE
│   └── shared/
│       ├── config.py                            # MODIFY — extend Settings
│       ├── prompts.py                           # MODIFY — load parser/tailor prompts
│       ├── slug.py                              # CREATE — slugify + URL detect
│       ├── selection.py                         # CREATE — tag-overlap pre-filter
│       ├── resume_parser.py                     # CREATE — strict markdown parser
│       ├── resume_render.py                     # CREATE — Jinja + WeasyPrint
│       ├── jd_fetch.py                          # CREATE — httpx + bs4
│       └── checkpoints.py                       # CREATE — write-and-wait helpers
├── templates/
│   ├── resume.html                              # CREATE — default
│   └── resume_compact.html                      # CREATE — overflow variant
├── config/
│   └── settings.yaml.example                    # MODIFY — add model.tailor
├── tests/
│   ├── test_config.py                           # MODIFY — extended Settings fields
│   ├── test_slug.py                             # CREATE
│   ├── test_selection.py                        # CREATE
│   ├── test_resume_parser.py                    # CREATE
│   ├── test_jd_fetch.py                         # CREATE
│   └── test_apply_flow.py                       # CREATE — integration with mocked LLM
└── README.md                                    # MODIFY — Phase 2 usage
```

**Responsibility boundaries:**

- `slug.py` — pure functions: slugify a string, detect URL vs file, suffix collision (`_2`, `_3`).
- `selection.py` — pure function: given `parsed.json` + `index.yaml` chunks, compute scores, return top-N + always-included current.
- `resume_parser.py` — pure function: strict markdown text → `Resume` dataclass. Raises `DesignerFormatError`.
- `resume_render.py` — `Resume` → HTML → PDF. Knows about Jinja, WeasyPrint, pypdf. Calls `resume_parser.parse_resume()` internally.
- `jd_fetch.py` — fetch URL or read file → plain text. No knowledge of Parser.
- `checkpoints.py` — write-and-wait helpers: terminal prompts with `[c]/[e]/[v]/[r]/[a]` shapes, plus the editor-spawn-and-revalidate loop.
- `parser.py` — orchestrates Parser stage: fetch → LLM extract → write artifacts → checkpoint → commit.
- `tailor.py` — orchestrates Tailor stage: pre-filter → LLM compose → strict-format validation → checkpoint → commit. Implements `[r] re-tailor`.
- `designer.py` — orchestrates Designer stage: parse → render → page-count → overflow checkpoint → commit.
- `apply.py` — orchestrates all three stages sequentially with per-stage handoff.

Each module ≤ ~150 lines aside from `tailor.py` (the most complex).

---

## Task 1: Phase 2 dependencies + extended Settings

**Files:**
- Modify: `pyproject.toml`
- Modify: `config/settings.yaml.example`
- Modify: `agents/shared/config.py`
- Modify: `tests/test_config.py`

- [ ] **Step 1: Update `pyproject.toml` dependencies**

Add to the `dependencies` list (keep existing entries):

```toml
[project]
name = "resume-generator-agent"
version = "0.2.0"
description = "One-command CLI pipeline for tailored resumes."
requires-python = ">=3.11"
dependencies = [
    "claude-agent-sdk>=0.1.0",
    "pyyaml>=6.0",
    "rich>=13.7.0",
    "prompt-toolkit>=3.0",
    "httpx>=0.27",
    "beautifulsoup4>=4.12",
    "weasyprint>=62",
    "pypdf>=4.0",
    "jinja2>=3.1",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-mock>=3.12",
    "respx>=0.21",
]

[project.scripts]
maintain = "agents.maintainer:main"
apply = "agents.apply:main"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["agents*"]
```

- [ ] **Step 2: Reinstall with new deps**

Run:
```bash
source .venv/bin/activate
pip install -e '.[dev]'
```

Expected: installs httpx, bs4, weasyprint, pypdf, jinja2, prompt-toolkit, respx successfully. WeasyPrint may print a warning if cairo/pango are missing — install them now:

```bash
brew install cairo pango gdk-pixbuf libffi
```

Then verify:
```bash
python -c "import weasyprint; weasyprint.HTML(string='<p>x</p>').write_pdf('/tmp/_t.pdf'); print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 3: Update `config/settings.yaml.example`**

Replace the file's contents with:

```yaml
# Copy to config/settings.yaml and edit as needed.
# config/settings.yaml is gitignored so personal preferences stay local.

data_dir: ~/resume-applications

model:
  default: claude-opus-4-7        # Maintainer + commit messages
  parser: claude-sonnet-4-6       # extraction is straightforward
  tailor: claude-opus-4-7         # composition is make-or-break

tailor:
  target_words: 600
  max_bullets_total: 18
  max_projects: 3
  candidate_pool:
    max_experience: 12
    max_projects: 6

designer:
  max_pages: 1
  default_template: resume.html
  compact_template: resume_compact.html

screener:                         # Phase 4
  target_length_words: 150
  voice: "professional, conversational, first person, no buzzwords"

git:
  auto_commit: true
```

- [ ] **Step 4: Extend `Settings` dataclass tests**

Append to `tests/test_config.py` (keep existing tests):

```python
def test_load_settings_extended_fields_have_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    # Phase 1 fields still work.
    assert s.model == "claude-opus-4-7"
    # Phase 2 fields fall back to documented defaults.
    assert s.parser_model == "claude-sonnet-4-6"
    assert s.tailor_model == "claude-opus-4-7"
    assert s.target_words == 600
    assert s.max_bullets_total == 18
    assert s.max_projects == 3
    assert s.max_experience_pool == 12
    assert s.max_projects_pool == 6
    assert s.designer_max_pages == 1
    assert s.default_template == "resume.html"
    assert s.compact_template == "resume_compact.html"


def test_load_settings_reads_phase2_overrides(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        "model:\n"
        "  default: claude-sonnet-4-6\n"
        "  parser: claude-haiku-4-5-20251001\n"
        "  tailor: claude-opus-4-7\n"
        "tailor:\n"
        "  target_words: 550\n"
        "  candidate_pool:\n"
        "    max_experience: 8\n"
        "designer:\n"
        "  max_pages: 2\n"
    )
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.model == "claude-sonnet-4-6"
    assert s.parser_model == "claude-haiku-4-5-20251001"
    assert s.tailor_model == "claude-opus-4-7"
    assert s.target_words == 550
    assert s.max_experience_pool == 8
    assert s.designer_max_pages == 2
    # Untouched values keep defaults.
    assert s.max_projects_pool == 6
```

- [ ] **Step 5: Run tests to verify they fail**

Run: `pytest tests/test_config.py -v`
Expected: the two new tests FAIL with `AttributeError: 'Settings' object has no attribute 'parser_model'`. Existing 7 tests still PASS.

- [ ] **Step 6: Extend `Settings` and `load_settings` in `agents/shared/config.py`**

Replace the `Settings` dataclass and `load_settings` function with:

```python
@dataclass(frozen=True)
class Settings:
    # Phase 1 fields (unchanged)
    data_dir: Path
    model: str
    git_auto_commit: bool
    # Phase 2 fields
    parser_model: str
    tailor_model: str
    target_words: int
    max_bullets_total: int
    max_projects: int
    max_experience_pool: int
    max_projects_pool: int
    designer_max_pages: int
    default_template: str
    compact_template: str


def load_settings(cli_data_dir: str | None = None) -> Settings:
    raw = _read_settings_file()
    model = raw.get("model") or {}
    tailor = raw.get("tailor") or {}
    pool = tailor.get("candidate_pool") or {}
    designer = raw.get("designer") or {}
    return Settings(
        data_dir=resolve_data_dir(cli_data_dir),
        model=model.get("default", "claude-opus-4-7"),
        git_auto_commit=(raw.get("git") or {}).get("auto_commit", True),
        parser_model=model.get("parser", "claude-sonnet-4-6"),
        tailor_model=model.get("tailor", "claude-opus-4-7"),
        target_words=tailor.get("target_words", 600),
        max_bullets_total=tailor.get("max_bullets_total", 18),
        max_projects=tailor.get("max_projects", 3),
        max_experience_pool=pool.get("max_experience", 12),
        max_projects_pool=pool.get("max_projects", 6),
        designer_max_pages=designer.get("max_pages", 1),
        default_template=designer.get("default_template", "resume.html"),
        compact_template=designer.get("compact_template", "resume_compact.html"),
    )
```

(`_read_settings_file`, `resolve_data_dir`, `DEFAULT_DATA_DIR`, and `SETTINGS_PATH` are unchanged.)

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/test_config.py -v`
Expected: 9 tests PASS.

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml config/settings.yaml.example agents/shared/config.py tests/test_config.py
git commit -m "feat(config): Phase 2 deps + extended Settings dataclass"
```

---

## Task 2: Slug + URL detection

**Files:**
- Create: `agents/shared/slug.py`
- Create: `tests/test_slug.py`

Pure functions. Used by Parser to build the app-folder name and detect URL vs file input.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_slug.py`:

```python
from pathlib import Path

import pytest

from agents.shared.slug import (
    is_url,
    slugify,
    build_app_folder,
    next_available_app_folder,
)


def test_slugify_basic_lowercase_and_hyphens():
    assert slugify("Senior Backend Engineer") == "senior-backend-engineer"


def test_slugify_strips_punctuation():
    assert slugify("Acme, Inc.") == "acme-inc"


def test_slugify_collapses_repeated_separators():
    assert slugify("Acme  --  Corp!!!") == "acme-corp"


def test_slugify_strips_leading_and_trailing_separators():
    assert slugify("  -- Hello -- ") == "hello"


def test_slugify_drops_non_ascii():
    assert slugify("Café — Engineer") == "cafe-engineer"


def test_slugify_empty_string_yields_unknown():
    assert slugify("") == "unknown"
    assert slugify("   ") == "unknown"
    assert slugify("///") == "unknown"


def test_is_url_detects_http_and_https():
    assert is_url("http://example.com/jobs/1") is True
    assert is_url("https://example.com/jobs/1") is True


def test_is_url_rejects_file_paths():
    assert is_url("/tmp/jd.md") is False
    assert is_url("./relative/path.md") is False
    assert is_url("plain-string") is False


def test_build_app_folder_format():
    folder = build_app_folder(
        data_dir=Path("/data"),
        company="Acme Corp",
        role="Senior Backend Engineer",
        date_yyyymmdd="20260507",
    )
    assert folder == Path("/data/acme-corp_senior-backend-engineer_20260507")


def test_next_available_app_folder_returns_base_when_unused(tmp_path):
    base = tmp_path / "acme_be_20260507"
    assert next_available_app_folder(base) == base


def test_next_available_app_folder_suffixes_2_3_on_collision(tmp_path):
    base = tmp_path / "acme_be_20260507"
    base.mkdir()
    assert next_available_app_folder(base) == tmp_path / "acme_be_20260507_2"
    (tmp_path / "acme_be_20260507_2").mkdir()
    assert next_available_app_folder(base) == tmp_path / "acme_be_20260507_3"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_slug.py -v`
Expected: all 11 FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/slug.py`:

```python
from __future__ import annotations

import re
import unicodedata
from pathlib import Path


def is_url(value: str) -> bool:
    return value.startswith("http://") or value.startswith("https://")


def slugify(value: str) -> str:
    """Lowercase, ASCII-only, separator-collapsed slug.

    Returns 'unknown' if the input has no slug-able characters.
    """
    # Drop accents to ASCII (e.g., 'é' → 'e').
    normalized = unicodedata.normalize("NFKD", value)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    lowered = ascii_only.lower()
    # Anything that isn't [a-z0-9] becomes a separator.
    replaced = re.sub(r"[^a-z0-9]+", "-", lowered)
    trimmed = replaced.strip("-")
    return trimmed or "unknown"


def build_app_folder(
    *,
    data_dir: Path,
    company: str,
    role: str,
    date_yyyymmdd: str,
) -> Path:
    return data_dir / f"{slugify(company)}_{slugify(role)}_{date_yyyymmdd}"


def next_available_app_folder(base: Path) -> Path:
    """Return `base` if it doesn't exist, else `base_2`, `base_3`, ...

    Used as a Phase-2 stopgap until resume-from-stage (Phase 3) replaces it.
    """
    if not base.exists():
        return base
    suffix = 2
    while True:
        candidate = base.with_name(f"{base.name}_{suffix}")
        if not candidate.exists():
            return candidate
        suffix += 1
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_slug.py -v`
Expected: all 11 PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/slug.py tests/test_slug.py
git commit -m "feat(slug): slugify + URL detect + app-folder collision suffix"
```

---

## Task 3: Tag-overlap selection (Tailor pre-filter)

**Files:**
- Create: `agents/shared/selection.py`
- Create: `tests/test_selection.py`

Deterministic candidate-pool narrowing. Computes a score for every chunk in `index.yaml`, takes top-N per type, always includes `current: true` experience chunks.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_selection.py`:

```python
from agents.shared.selection import select_candidates, ChunkRef


def _ref(path, type_, skill_tags, current=False):
    return ChunkRef(path=path, type=type_, skill_tags=skill_tags, current=current)


def test_score_is_skill_tag_overlap_count():
    chunks = [
        _ref("experience/a.md", "experience", ["python", "sql"]),
        _ref("experience/b.md", "experience", ["python", "sql", "airflow"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python", "sql", "airflow"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # b matches all 3, a matches 2 → b ranks first
    assert paths == ["experience/b.md", "experience/a.md"]


def test_top_n_truncation_per_type():
    chunks = [
        _ref(f"experience/{i}.md", "experience", ["python"]) for i in range(15)
    ] + [
        _ref(f"projects/{i}.md", "project", ["python"]) for i in range(10)
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=12,
        max_projects=6,
    )
    exp = [c for c in selected if c.type == "experience"]
    proj = [c for c in selected if c.type == "project"]
    assert len(exp) == 12
    assert len(proj) == 6


def test_current_experience_always_included_even_if_zero_overlap():
    chunks = [
        _ref("experience/current.md", "experience", ["unrelated"], current=True),
        _ref("experience/old1.md", "experience", ["python"]),
        _ref("experience/old2.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # current.md has zero overlap but still appears.
    assert "experience/current.md" in paths


def test_current_inclusion_does_not_double_count_when_already_in_top_n():
    chunks = [
        _ref("experience/current.md", "experience", ["python", "sql"], current=True),
        _ref("experience/old.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python", "sql"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    assert paths.count("experience/current.md") == 1
    assert len(selected) == 2


def test_ties_broken_by_index_order_for_determinism():
    chunks = [
        _ref("experience/first.md", "experience", ["python"]),
        _ref("experience/second.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=2,
        max_projects=2,
    )
    assert [c.path for c in selected] == ["experience/first.md", "experience/second.md"]


def test_empty_jd_tags_includes_only_current_chunks():
    chunks = [
        _ref("experience/current.md", "experience", ["python"], current=True),
        _ref("experience/old.md", "experience", ["python"]),
        _ref("projects/p.md", "project", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=[],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # All scores are 0; only the current chunk is force-included.
    # Other chunks fill remaining slots up to max_*; that's fine.
    assert "experience/current.md" in paths
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_selection.py -v`
Expected: all 6 FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/selection.py`:

```python
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRef:
    path: str
    type: str               # "experience" | "project"
    skill_tags: list[str]
    current: bool = False
    score: int = 0


def _score(chunk_tags: list[str], jd_tags: list[str]) -> int:
    jd_set = set(jd_tags)
    return sum(1 for t in chunk_tags if t in jd_set)


def select_candidates(
    *,
    chunks: list[ChunkRef],
    jd_skill_tags: list[str],
    max_experience: int,
    max_projects: int,
) -> list[ChunkRef]:
    """Compute scores, return top-N per type with current: true experience always included.

    Order within the result: same-type chunks ordered by score desc, then by
    original index (stable sort). Experience chunks come before projects in the
    final list — Tailor's prompt orders them this way.
    """
    scored = [
        ChunkRef(
            path=c.path,
            type=c.type,
            skill_tags=c.skill_tags,
            current=c.current,
            score=_score(c.skill_tags, jd_skill_tags),
        )
        for c in chunks
    ]

    def _top(type_: str, limit: int) -> list[ChunkRef]:
        of_type = [c for c in scored if c.type == type_]
        # Stable sort: Python's sorted is stable, so equal-score chunks keep input order.
        ranked = sorted(of_type, key=lambda c: -c.score)
        return ranked[:limit]

    experience = _top("experience", max_experience)
    projects = _top("project", max_projects)

    # Force-include current: true experience chunks not already in the top.
    current_paths = {c.path for c in experience}
    for c in scored:
        if c.type == "experience" and c.current and c.path not in current_paths:
            experience.append(c)
            current_paths.add(c.path)

    return experience + projects
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_selection.py -v`
Expected: all 6 PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/selection.py tests/test_selection.py
git commit -m "feat(selection): tag-overlap pre-filter with current-rule"
```

---

## Task 4: Strict markdown parser

**Files:**
- Create: `agents/shared/resume_parser.py`
- Create: `tests/test_resume_parser.py`

The linchpin module. Converts `tailor/resume.md` into a typed `Resume` dataclass, fails loud on any structural deviation. Heavy test coverage — content-level flexibility plus structural rigidity.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_resume_parser.py`:

```python
import pytest

from agents.shared.resume_parser import (
    DesignerFormatError,
    Resume,
    Role,
    Project,
    parse_resume,
)


VALID_RESUME = """\
# Agastya Mahi
## Principal Analytics Engineer
Bay Area, CA · (904)-616-3095 · mahi.agastya@gmail.com

## Summary
Strategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in
architecting SOX-ready data systems, canonical financial datasets, and AI-driven
internal tools.

## Experience

### Upgrade Inc.
Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present
- Architected golden datasets tracking core financial components.
- Built proof-of-concept AI tooling for non-technical stakeholders.

### Upgrade Inc.
Senior Analytics Engineer | Bay Area, CA | Apr 2018 – May 2022
- Engineered metrics layer powering executive dashboards.

### Elementum
Analytics Engineer | Mountain View, CA | Nov 2016 – Mar 2018
- Built ETL pipelines for fleet intelligence.

## Projects

### Golden Financial Datasets (2024)
Designed and own a 35-table star-schema warehouse on Redshift modeling the loan
lifecycle. Pipelines load 60M rows/day with incremental processing and validation.

## Education
- B.S. Computer Science, Some University, 2016

## Skills
- **Languages:** SQL, Python.
- **Data Engineering:** Airflow, dbt, Spark.
"""


def test_parses_full_valid_resume():
    r = parse_resume(VALID_RESUME)
    assert isinstance(r, Resume)
    assert r.name == "Agastya Mahi"
    assert r.headline == "Principal Analytics Engineer"
    assert "904" in r.contact_line
    assert "Strategic" in r.summary
    assert len(r.experience) == 3
    assert r.experience[0].company == "Upgrade Inc."
    assert r.experience[0].title == "Principal Analytics Engineer"
    assert r.experience[0].location == "Bay Area, CA"
    assert r.experience[0].start == "Jun 2022"
    assert r.experience[0].end == "Present"
    assert len(r.experience[0].bullets) == 2
    assert r.experience[0].bullets[0].startswith("Architected")
    assert len(r.projects) == 1
    assert r.projects[0].title == "Golden Financial Datasets"
    assert r.projects[0].year == "2024"
    assert "star-schema" in r.projects[0].description
    assert "Computer Science" in r.education
    assert "SQL" in r.skills


def test_summary_paragraph_count_is_flexible():
    md = VALID_RESUME.replace(
        "Strategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.",
        "First paragraph.\n\nSecond paragraph.\n\nThird paragraph.",
    )
    r = parse_resume(md)
    assert "First paragraph." in r.summary
    assert "Third paragraph." in r.summary


def test_projects_section_optional():
    md = "\n".join(
        line for line in VALID_RESUME.splitlines()
        if not line.startswith("## Projects")
        and not line.startswith("### Golden Financial Datasets")
        and "star-schema warehouse" not in line
        and "Pipelines load 60M" not in line
    )
    r = parse_resume(md)
    assert r.projects == []


def test_missing_name_heading_raises():
    md = VALID_RESUME.replace("# Agastya Mahi\n", "")
    with pytest.raises(DesignerFormatError, match="line 1"):
        parse_resume(md)


def test_missing_headline_raises():
    md = VALID_RESUME.replace("## Principal Analytics Engineer\n", "")
    with pytest.raises(DesignerFormatError, match="headline"):
        parse_resume(md)


def test_more_than_one_blank_line_between_name_and_headline_raises():
    md = VALID_RESUME.replace(
        "# Agastya Mahi\n## Principal Analytics Engineer\n",
        "# Agastya Mahi\n\n\n## Principal Analytics Engineer\n",
    )
    with pytest.raises(DesignerFormatError, match="headline"):
        parse_resume(md)


def test_missing_summary_section_raises():
    md = VALID_RESUME.replace("## Summary\n", "## NotSummary\n")
    with pytest.raises(DesignerFormatError, match="Summary"):
        parse_resume(md)


def test_unknown_section_raises():
    md = VALID_RESUME.replace("## Skills", "## Hobbies")
    with pytest.raises(DesignerFormatError, match="unexpected section"):
        parse_resume(md)


def test_role_line_missing_pipes_raises():
    md = VALID_RESUME.replace(
        "Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present",
        "Principal Analytics Engineer Bay Area CA Jun 2022 Present",
        1,
    )
    with pytest.raises(DesignerFormatError, match="role line"):
        parse_resume(md)


def test_bullet_without_dash_prefix_raises():
    md = VALID_RESUME.replace(
        "- Architected golden datasets tracking core financial components.",
        "Architected golden datasets tracking core financial components.",
    )
    with pytest.raises(DesignerFormatError, match="bullet"):
        parse_resume(md)


def test_section_order_swap_raises():
    # Swap Experience and Summary.
    md = VALID_RESUME.replace(
        "## Summary\nStrategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.\n\n## Experience",
        "## Experience\n\n## Summary\nStrategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.",
    )
    with pytest.raises(DesignerFormatError, match="order"):
        parse_resume(md)


def test_em_dash_and_en_dash_both_accepted_in_role_dates():
    md_em = VALID_RESUME  # contains – (en-dash)
    md_hyphen = VALID_RESUME.replace(" – ", " - ")
    r_em = parse_resume(md_em)
    r_hy = parse_resume(md_hyphen)
    assert r_em.experience[0].end == "Present"
    assert r_hy.experience[0].end == "Present"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resume_parser.py -v`
Expected: all 12 FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/resume_parser.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator


REQUIRED_ORDER = ["Summary", "Experience", "Education", "Skills"]
OPTIONAL_SECTIONS = {"Projects"}
ALL_KNOWN_SECTIONS = set(REQUIRED_ORDER) | OPTIONAL_SECTIONS


class DesignerFormatError(ValueError):
    """Raised when tailor/resume.md doesn't match the strict format."""


@dataclass(frozen=True)
class Role:
    company: str
    title: str
    location: str
    start: str
    end: str
    bullets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Project:
    title: str
    year: str
    description: str


@dataclass(frozen=True)
class Resume:
    name: str
    headline: str
    contact_line: str
    summary: str
    experience: list[Role]
    projects: list[Project]
    education: str
    skills: str


def _err(line_no: int, msg: str) -> DesignerFormatError:
    return DesignerFormatError(f"line {line_no}: {msg}")


def parse_resume(text: str) -> Resume:
    lines = text.splitlines()

    # 1. Name (first non-blank line).
    cursor = 0
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    if cursor >= len(lines) or not lines[cursor].startswith("# "):
        raise _err(cursor + 1, "expected '# {Name}' as first non-blank line")
    name = lines[cursor][2:].strip()
    cursor += 1

    # 2. Headline (zero or one blank line, then '## {Headline}').
    blanks = 0
    while cursor < len(lines) and not lines[cursor].strip():
        blanks += 1
        cursor += 1
    if blanks > 1 or cursor >= len(lines) or not lines[cursor].startswith("## "):
        raise _err(cursor + 1, "expected '## {Tailored headline}' after name (zero or one blank line)")
    # Disambiguate: if this '## ' is one of the known section names, headline is missing.
    headline_candidate = lines[cursor][3:].strip()
    if headline_candidate in ALL_KNOWN_SECTIONS:
        raise _err(cursor + 1, "expected '## {Tailored headline}' before any section heading")
    headline = headline_candidate
    cursor += 1

    # 3. Contact line (first non-blank line after headline).
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    if cursor >= len(lines):
        raise _err(cursor, "expected contact line after headline")
    contact_line = lines[cursor].strip()
    cursor += 1

    # 4. Sections — top-level '## ' headings in required order, with optional Projects.
    sections: dict[str, list[str]] = {}
    section_order: list[str] = []
    while cursor < len(lines):
        line = lines[cursor]
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading not in ALL_KNOWN_SECTIONS:
                raise _err(cursor + 1, f"unexpected section '## {heading}'")
            sections[heading] = []
            section_order.append(heading)
            cursor += 1
            while cursor < len(lines) and not lines[cursor].startswith("## "):
                sections[heading].append(lines[cursor])
                cursor += 1
        elif line.startswith("# "):
            raise _err(cursor + 1, "unexpected top-level '# ' heading after name")
        else:
            cursor += 1

    # 5. Validate required sections are present and ordered.
    expected_filtered = [s for s in section_order if s in REQUIRED_ORDER]
    if expected_filtered != [s for s in REQUIRED_ORDER if s in section_order]:
        raise _err(0, "section order is wrong; expected Summary → Experience → (Projects) → Education → Skills")
    for required in REQUIRED_ORDER:
        if required not in sections:
            raise _err(0, f"missing required section '## {required}'")
    if "Projects" in section_order:
        # Must appear between Experience and Education.
        order = section_order
        try:
            i_proj = order.index("Projects")
            i_exp = order.index("Experience")
            i_edu = order.index("Education")
        except ValueError as e:
            raise _err(0, str(e)) from e
        if not (i_exp < i_proj < i_edu):
            raise _err(0, "Projects section must appear between Experience and Education")

    summary = "\n".join(sections["Summary"]).strip()
    experience = _parse_experience(sections["Experience"])
    projects = _parse_projects(sections.get("Projects", []))
    education = "\n".join(sections["Education"]).strip()
    skills = "\n".join(sections["Skills"]).strip()

    return Resume(
        name=name,
        headline=headline,
        contact_line=contact_line,
        summary=summary,
        experience=experience,
        projects=projects,
        education=education,
        skills=skills,
    )


def _parse_experience(section_lines: list[str]) -> list[Role]:
    roles: list[Role] = []
    i = 0
    while i < len(section_lines):
        line = section_lines[i]
        if not line.startswith("### "):
            i += 1
            continue
        company = line[4:].strip()
        # Next non-blank line must be the role line. We allow zero blank lines.
        i += 1
        if i >= len(section_lines) or not section_lines[i].strip():
            raise _err(0, f"role line must immediately follow '### {company}' with no blank line")
        role_line = section_lines[i].strip()
        title, location, start, end = _parse_role_line(role_line)
        i += 1
        bullets: list[str] = []
        while i < len(section_lines) and not section_lines[i].startswith("### "):
            l = section_lines[i]
            if not l.strip():
                i += 1
                continue
            if not l.startswith("- "):
                raise _err(0, f"bullet under '### {company}' must start with '- ', got: {l!r}")
            bullets.append(l[2:].strip())
            i += 1
        roles.append(Role(company=company, title=title, location=location, start=start, end=end, bullets=bullets))
    return roles


def _parse_role_line(line: str) -> tuple[str, str, str, str]:
    parts = [p.strip() for p in line.split("|")]
    if len(parts) != 3:
        raise _err(0, f"role line must be '{{Title}} | {{Location}} | {{Start}} – {{End}}', got: {line!r}")
    title, location, dates = parts
    # Accept en-dash, em-dash, or hyphen between dates.
    for sep in (" – ", " — ", " - "):
        if sep in dates:
            start, end = dates.split(sep, 1)
            return title, location, start.strip(), end.strip()
    raise _err(0, f"role line dates must use ' – ', ' — ', or ' - ' separator, got: {dates!r}")


def _parse_projects(section_lines: list[str]) -> list[Project]:
    projects: list[Project] = []
    i = 0
    while i < len(section_lines):
        line = section_lines[i]
        if not line.startswith("### "):
            i += 1
            continue
        heading = line[4:].strip()
        # Expected: '{Title} ({Year})'
        if not heading.endswith(")") or "(" not in heading:
            raise _err(0, f"project heading must be '{{Title}} ({{Year}})', got: {heading!r}")
            
        title, year_paren = heading.rsplit("(", 1)
        title = title.strip()
        year = year_paren.rstrip(")").strip()
        # Description: subsequent lines until next ### or end.
        i += 1
        desc_lines: list[str] = []
        while i < len(section_lines) and not section_lines[i].startswith("### "):
            desc_lines.append(section_lines[i])
            i += 1
        description = "\n".join(desc_lines).strip()
        projects.append(Project(title=title, year=year, description=description))
    return projects
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_resume_parser.py -v`
Expected: all 12 PASS. If any fail, fix the parser inline; the parser should fail loud with the exact phrasing each test asserts on (`match=` substrings).

- [ ] **Step 5: Commit**

```bash
git add agents/shared/resume_parser.py tests/test_resume_parser.py
git commit -m "feat(resume_parser): strict markdown → Resume dataclass with fail-loud errors"
```

---

## Task 5: HTML templates + Jinja/WeasyPrint render glue

**Files:**
- Create: `templates/resume.html`
- Create: `templates/resume_compact.html`
- Create: `agents/shared/resume_render.py`

Templates are visual; verified by rendering a fixture `Resume` to PDF and opening it manually. The render glue groups same-company adjacent experience entries before passing to the template.

- [ ] **Step 1: Create `templates/resume.html`**

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{{ name }} — Resume</title>
<style>
  @page { size: letter; margin: 0.6in 0.7in; }
  body { font-family: 'Lato', 'Helvetica Neue', Helvetica, Arial, sans-serif; font-size: 10pt; line-height: 1.35; color: #222; margin: 0; }
  .header { display: grid; grid-template-columns: 1fr auto; align-items: start; column-gap: 1em; margin-bottom: 0.3em; }
  .name-block { grid-column: 1 / 2; text-align: center; }
  .name { font-size: 22pt; font-weight: 700; margin: 0; }
  .headline { font-size: 13pt; font-weight: 700; color: #c53030; margin: 0.1em 0 0; }
  .contact { grid-column: 2 / 3; grid-row: 1 / 3; font-size: 9pt; text-align: right; }
  .contact div { margin: 0.05em 0; }
  .contact .phone { color: #c53030; }
  .contact a { color: #1976d2; text-decoration: none; }
  .divider { color: #c53030; font-weight: 700; letter-spacing: 0.2em; text-align: left; font-size: 10pt; margin: 0.4em 0 0.3em; }
  h2.section { font-size: 11pt; font-weight: 700; margin: 0 0 0.4em; border-bottom: 1px solid #222; display: inline-block; padding-bottom: 1px; }
  .summary { text-align: justify; margin: 0.2em 0 0.4em; }
  .company { font-weight: 700; margin-top: 0.5em; }
  .role-line { display: flex; justify-content: space-between; font-style: italic; font-size: 9.5pt; margin-top: 0.1em; }
  ul { margin: 0.2em 0 0.4em 1.2em; padding: 0; }
  li { margin-bottom: 0.2em; text-align: justify; }
  .project-title { font-weight: 700; margin-top: 0.4em; }
  .project-desc { margin: 0.1em 0 0.4em; text-align: justify; }
  .skills ul { margin: 0.2em 0 0 1.2em; }
  .skills li { margin-bottom: 0.15em; }
</style>
</head>
<body>

<div class="header">
  <div class="name-block">
    <div class="name">{{ name }}</div>
    <div class="headline">{{ headline }}</div>
  </div>
  <div class="contact">{{ contact_html | safe }}</div>
</div>

<div class="divider">ㅡㅡㅡ</div>
<div class="summary">{{ summary }}</div>

<div class="divider">ㅡㅡㅡ</div>
<h2 class="section">Experience</h2>
{% for company, roles in experience_grouped %}
  <div class="company">{{ company }}</div>
  {% for r in roles %}
    <div class="role-line"><span>{{ r.title }}</span><span>{{ r.start }} – {{ r.end }}</span></div>
    <ul>
    {% for b in r.bullets %}
      <li>{{ b }}</li>
    {% endfor %}
    </ul>
  {% endfor %}
{% endfor %}

{% if projects %}
<div class="divider">ㅡㅡㅡ</div>
<h2 class="section">Projects</h2>
{% for p in projects %}
  <div class="project-title">{{ p.title }} ({{ p.year }})</div>
  <div class="project-desc">{{ p.description }}</div>
{% endfor %}
{% endif %}

<div class="divider">ㅡㅡㅡ</div>
<h2 class="section">Education</h2>
<div class="education">{{ education_html | safe }}</div>

<div class="divider">ㅡㅡㅡ</div>
<h2 class="section">Skills</h2>
<div class="skills">{{ skills_html | safe }}</div>

</body>
</html>
```

- [ ] **Step 2: Create `templates/resume_compact.html`**

Same content as `resume.html` but with tighter margins/line-height. Copy the file and change the `<style>` block's first three rules:

```css
@page { size: letter; margin: 0.45in 0.55in; }
body { font-family: 'Lato', 'Helvetica Neue', Helvetica, Arial, sans-serif; font-size: 9.5pt; line-height: 1.25; color: #222; margin: 0; }
ul { margin: 0.15em 0 0.3em 1.1em; padding: 0; }
```

(Keep all other CSS rules and HTML body identical.)

- [ ] **Step 3: Create `agents/shared/resume_render.py`**

```python
from __future__ import annotations

from itertools import groupby
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .resume_parser import Resume, Role


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATES_DIR = _PROJECT_ROOT / "templates"


def _group_experience_by_company(experience: list[Role]) -> list[tuple[str, list[Role]]]:
    """Group adjacent same-company entries; preserve original order."""
    groups: list[tuple[str, list[Role]]] = []
    for company, roles in groupby(experience, key=lambda r: r.company):
        groups.append((company, list(roles)))
    return groups


def _markdown_to_html(md: str) -> str:
    """Render small markdown blocks (education, skills, contact) to HTML.

    We use a tiny inline renderer to avoid a heavy markdown dep:
    - bullets ('- ' lines) → <ul><li>...</li></ul>
    - **bold** → <strong>...</strong>
    - bullet/paragraph mix supported.
    """
    import re
    html_lines: list[str] = []
    in_list = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.startswith("- "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            content = line[2:]
            content = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", content)
            html_lines.append(f"<li>{content}</li>")
        else:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            if line:
                content = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
                html_lines.append(f"<div>{content}</div>")
    if in_list:
        html_lines.append("</ul>")
    return "\n".join(html_lines)


def _contact_to_html(contact_line: str) -> str:
    """Render the dot/separator-style contact line into the right-side block.

    Splits on '·' or '|' and renders each segment as its own <div>.
    Phone (digits-heavy segment) gets the .phone class; email gets a mailto link.
    """
    import re
    parts = [p.strip() for p in re.split(r"[·|]", contact_line) if p.strip()]
    out: list[str] = []
    for p in parts:
        if "@" in p:
            out.append(f'<div><a href="mailto:{p}">{p}</a></div>')
        elif sum(c.isdigit() for c in p) >= 6:
            out.append(f'<div class="phone">{p}</div>')
        else:
            out.append(f"<div>{p}</div>")
    return "\n".join(out)


def render_resume_to_html(resume: Resume, template_name: str) -> str:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template(template_name)
    return template.render(
        name=resume.name,
        headline=resume.headline,
        contact_html=_contact_to_html(resume.contact_line),
        summary=resume.summary,
        experience_grouped=_group_experience_by_company(resume.experience),
        projects=resume.projects,
        education_html=_markdown_to_html(resume.education),
        skills_html=_markdown_to_html(resume.skills),
    )


def render_html_to_pdf(html: str, pdf_path: Path) -> None:
    from weasyprint import HTML
    HTML(string=html, base_url=str(_TEMPLATES_DIR)).write_pdf(str(pdf_path))


def count_pdf_pages(pdf_path: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(pdf_path)).pages)
```

- [ ] **Step 4: Smoke-render to verify**

Create `/tmp/_smoke_render.py`:

```python
from pathlib import Path
from agents.shared.resume_parser import parse_resume
from agents.shared.resume_render import (
    render_resume_to_html, render_html_to_pdf, count_pdf_pages,
)

VALID_RESUME = """\
# Agastya Mahi
## Principal Analytics Engineer
Bay Area, CA · (904)-616-3095 · mahi.agastya@gmail.com

## Summary
Strategic Principal Analytics Engineer with 8+ years in FinTech.

## Experience

### Upgrade Inc.
Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present
- Architected golden datasets tracking core financial components.

### Elementum
Analytics Engineer | Mountain View, CA | Nov 2016 – Mar 2018
- Built ETL pipelines for fleet intelligence.

## Education
- B.S. Computer Science

## Skills
- **Languages:** SQL, Python.
"""

r = parse_resume(VALID_RESUME)
html = render_resume_to_html(r, "resume.html")
Path("/tmp/_resume.html").write_text(html)
render_html_to_pdf(html, Path("/tmp/_resume.pdf"))
print("pages:", count_pdf_pages(Path("/tmp/_resume.pdf")))
```

Run: `python /tmp/_smoke_render.py`

Expected: prints `pages: 1` (or 2 — that's fine for the smoke test, the overflow path is tested elsewhere). Open `/tmp/_resume.pdf` in Preview and visually verify it looks like the user's existing PDF style: centered name, orange headline, right-aligned contact, orange dividers, italic role/date, justified body.

```bash
open /tmp/_resume.pdf
```

If the visual is off, iterate on `templates/resume.html` until it matches. Don't move to the next task until the visual is acceptable.

- [ ] **Step 5: Smoke-render the compact template**

Run the same command but swap `'resume.html'` → `'resume_compact.html'`. Verify it renders without errors and looks tighter.

- [ ] **Step 6: Commit**

```bash
git add templates/resume.html templates/resume_compact.html agents/shared/resume_render.py
git commit -m "feat(designer): HTML templates + Jinja/WeasyPrint render glue"
```

---

## Task 6: JD fetch helper

**Files:**
- Create: `agents/shared/jd_fetch.py`
- Create: `tests/test_jd_fetch.py`

`httpx` for fetching, `beautifulsoup4` for stripping HTML. Local files just read. No knowledge of Parser.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_jd_fetch.py`:

```python
import httpx
import pytest
import respx

from agents.shared.jd_fetch import fetch_jd_text, JDFetchError


def test_reads_local_file_as_utf8(tmp_path):
    f = tmp_path / "jd.md"
    f.write_text("# Job\nWe are hiring an engineer.\n", encoding="utf-8")
    text = fetch_jd_text(str(f))
    assert "We are hiring" in text


def test_local_file_missing_raises():
    with pytest.raises(JDFetchError, match="not found"):
        fetch_jd_text("/no/such/file.md")


@respx.mock
def test_fetches_url_and_strips_html():
    respx.get("https://example.com/job").mock(
        return_value=httpx.Response(
            200,
            html=(
                "<html><body><nav>nav</nav><main><h1>Senior Engineer</h1>"
                "<p>You will build things.</p></main><script>alert(1)</script></body></html>"
            ),
        )
    )
    text = fetch_jd_text("https://example.com/job")
    assert "Senior Engineer" in text
    assert "You will build things" in text
    # Script tags are stripped.
    assert "alert" not in text


@respx.mock
def test_url_timeout_raises_clean_error():
    respx.get("https://slow.example.com/job").mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(JDFetchError, match="couldn't fetch"):
        fetch_jd_text("https://slow.example.com/job")


@respx.mock
def test_url_http_error_raises_clean_error():
    respx.get("https://example.com/missing").mock(return_value=httpx.Response(404))
    with pytest.raises(JDFetchError, match="404"):
        fetch_jd_text("https://example.com/missing")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jd_fetch.py -v`
Expected: all 5 FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write minimal implementation**

Create `agents/shared/jd_fetch.py`:

```python
from __future__ import annotations

from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from .slug import is_url


class JDFetchError(RuntimeError):
    pass


_USER_AGENT = (
    "Mozilla/5.0 (compatible; resume-generator-agent/0.2; +https://example.invalid)"
)


def fetch_jd_text(source: str) -> str:
    """Return plain text for a JD given a URL or a local file path."""
    if is_url(source):
        return _fetch_url(source)
    return _read_file(source)


def _fetch_url(url: str) -> str:
    try:
        response = httpx.get(
            url,
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": _USER_AGENT},
        )
    except httpx.HTTPError as e:
        raise JDFetchError(
            f"couldn't fetch {url}; paste the JD into a file and pass that path instead. ({e})"
        ) from e
    if response.status_code >= 400:
        raise JDFetchError(
            f"fetch of {url} returned HTTP {response.status_code}; paste the JD into a file instead."
        )
    return _html_to_text(response.text)


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)


def _read_file(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        raise JDFetchError(f"file not found: {p}")
    return p.read_text(encoding="utf-8")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_jd_fetch.py -v`
Expected: all 5 PASS.

- [ ] **Step 5: Commit**

```bash
git add agents/shared/jd_fetch.py tests/test_jd_fetch.py
git commit -m "feat(jd_fetch): URL fetch + HTML strip + file read"
```

---

## Task 7: Checkpoint helpers (write-and-wait)

**Files:**
- Create: `agents/shared/checkpoints.py`

Reusable helpers for terminal-only `[Y/n/edit/abort]` and write-and-wait `[c/e/v/r/a]` shapes. Editor spawn + revalidation loop. Light testing — most behavior is presentational. The integration test (Task 12) exercises the flow.

- [ ] **Step 1: Create `agents/shared/checkpoints.py`**

```python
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
            f"{prompt_label} [Y]es / [edit] / [a]bort",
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
    pretty = " / ".join(f"[{o}]" for o in options)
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
```

- [ ] **Step 2: Verify imports**

Run:
```bash
python -c "from agents.shared.checkpoints import write_and_wait_checkpoint, CheckpointAction; print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 3: Commit**

```bash
git add agents/shared/checkpoints.py
git commit -m "feat(checkpoints): write-and-wait helpers + edit-and-revalidate loop"
```

---

## Task 8: Parser agent

**Files:**
- Create: `agents/prompts/parser_system.md`
- Create: `agents/parser.py`
- Modify: `agents/shared/prompts.py` — add `load_parser_system_prompt()`

LLM-using agent. We don't TDD the agent module itself; the integration test in Task 12 covers orchestration. The `parsed.json` schema is documented in the prompt and validated lightly at runtime.

- [ ] **Step 1: Create `agents/prompts/parser_system.md`**

```markdown
You are Parser, an extractor that converts a job description into a structured JSON record.

## Inputs you will receive

- `raw_jd_text` — the full job description text (already stripped of HTML).
- `canonical_skills` — the list of valid `skill_tags`. You MUST only emit tags from this list.

## Output

Return a single JSON object with EXACTLY these fields, in any order:

- `company` (string) — the hiring organization. If you cannot determine confidently, return an empty string.
- `role` (string) — the role title. If you cannot determine confidently, return an empty string.
- `location` (string) — e.g., "Remote", "San Francisco, CA", "Remote / NYC".
- `seniority` (string) — one of: `intern | junior | mid | senior | staff | principal | manager | director | unknown`.
- `must_have` (array of strings) — required qualifications, one per entry.
- `nice_to_have` (array of strings) — preferred qualifications.
- `responsibilities` (array of strings) — what the role actually does day-to-day.
- `compensation` (string) — salary range or comp note if stated; empty string otherwise.
- `skill_tags` (array of strings) — drawn ONLY from `canonical_skills`. Map JD requirements to the closest existing tag.
- `unmappable_tags` (array of strings) — JD-mentioned skills/technologies you couldn't confidently map to `canonical_skills`. These become a warning to the user, NOT new tags.
- `raw_text` (string) — copy of `raw_jd_text` verbatim (for downstream archiving).

## Rules

- Never invent skill_tags. If a JD mentions something not in `canonical_skills`, surface it in `unmappable_tags`.
- Be terse in must_have / nice_to_have / responsibilities — one short phrase per entry.
- If the JD is mostly a marketing blurb with little extractable signal, return what you can and put a note in `responsibilities[0]`.

Reply with ONLY the JSON object — no prose, no code fences.
```

- [ ] **Step 2: Add `load_parser_system_prompt` to `agents/shared/prompts.py`**

Append:

```python
def load_parser_system_prompt() -> str:
    return _load_text(_PROMPTS_DIR / "parser_system.md")


def load_tailor_system_prompt() -> str:
    """Note: tailor prompt has its own template substitutions; loaded raw here.

    Tailor module fills in dynamic context (JD, candidates, style guide, format spec)
    at call time.
    """
    return _load_text(_PROMPTS_DIR / "tailor_system.md")
```

- [ ] **Step 3: Create `agents/parser.py`**

```python
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml
from claude_agent_sdk import ClaudeAgentOptions, query

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    terminal_checkpoint_yneditabort,
)
from .shared.git_helpers import commit_in
from .shared.jd_fetch import fetch_jd_text
from .shared.prompts import load_parser_system_prompt
from .shared.slug import build_app_folder, is_url, next_available_app_folder
from .shared.terminal import print_error, print_info, print_panel


_REQUIRED_KEYS = {
    "company", "role", "location", "seniority",
    "must_have", "nice_to_have", "responsibilities",
    "compensation", "skill_tags", "unmappable_tags", "raw_text",
}


class ParserError(RuntimeError):
    pass


async def run_parser(
    *,
    source: str,
    data_dir: Path,
    parser_model: str,
    company_override: str | None,
    role_override: str | None,
    auto_commit: bool,
) -> tuple[Path, dict] | None:
    """Run the Parser stage. Returns (app_folder, parsed) or None on abort."""
    raw_text = fetch_jd_text(source)
    canonical_skills = _load_canonical_skills(data_dir / "master_resume" / "skills.yaml")

    parsed = await _extract(
        raw_text=raw_text,
        canonical_skills=canonical_skills,
        parser_model=parser_model,
    )

    # Apply CLI overrides BEFORE we slug the folder name.
    if company_override:
        parsed["company"] = company_override
    if role_override:
        parsed["role"] = role_override
    parsed["source"] = {"type": "url" if is_url(source) else "file", "value": source}
    parsed["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not parsed.get("company") or not parsed.get("role"):
        from .shared.terminal import ask
        if not parsed.get("company"):
            parsed["company"] = ask("Company (couldn't extract)", default="").strip() or "unknown"
        if not parsed.get("role"):
            parsed["role"] = ask("Role (couldn't extract)", default="").strip() or "unknown"

    today = datetime.now().strftime("%Y%m%d")
    base_folder = build_app_folder(
        data_dir=data_dir, company=parsed["company"], role=parsed["role"], date_yyyymmdd=today,
    )
    app_folder = next_available_app_folder(base_folder)
    parser_dir = app_folder / "parser"
    parser_dir.mkdir(parents=True)
    (parser_dir / "job_description.md").write_text(raw_text, encoding="utf-8")
    parsed_path = parser_dir / "parsed.json"
    parsed_path.write_text(json.dumps(parsed, indent=2), encoding="utf-8")

    print_panel(
        "Parser",
        f"Company: {parsed['company']}\n"
        f"Role: {parsed['role']}\n"
        f"Location: {parsed.get('location', '')}\n"
        f"Seniority: {parsed.get('seniority', 'unknown')}\n"
        f"Skill tags matched: {len(parsed.get('skill_tags', []))}\n"
        f"Unmappable warnings: {parsed.get('unmappable_tags', []) or '(none)'}\n"
        f"App folder: {app_folder}",
    )

    while True:
        action = terminal_checkpoint_yneditabort("Looks right?")
        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Parser checkpoint.")
            return None
        if action == CheckpointAction.EDIT:
            ok = edit_and_revalidate(
                parsed_path,
                validate=lambda txt: _validate_parsed_json(json.loads(txt)),
            )
            if ok:
                parsed = json.loads(parsed_path.read_text(encoding="utf-8"))
                continue
            # If invalid, loop and re-prompt.

    if auto_commit:
        commit_in(data_dir, f"Apply {parsed['company']}/{parsed['role']}: parser output")

    return app_folder, parsed


async def _extract(
    *,
    raw_text: str,
    canonical_skills: list[str],
    parser_model: str,
) -> dict:
    system = load_parser_system_prompt()
    user = (
        f"canonical_skills:\n{json.dumps(canonical_skills)}\n\n"
        f"raw_jd_text:\n{raw_text}"
    )
    last = ""
    async for message in query(
        prompt=user,
        options=ClaudeAgentOptions(model=parser_model, system_prompt=system),
    ):
        text = _extract_text(message)
        if text:
            last = text
    last = last.strip()
    # Strip code fences if the model returned them despite the instruction.
    if last.startswith("```"):
        last = last.strip("`").lstrip("json").strip()
    try:
        parsed = json.loads(last)
    except json.JSONDecodeError as e:
        raise ParserError(f"Parser model returned non-JSON output:\n{last}\n\n({e})")
    _validate_parsed_json(parsed)
    return parsed


def _validate_parsed_json(parsed: dict) -> None:
    missing = _REQUIRED_KEYS - set(parsed.keys())
    if missing:
        raise ParserError(f"parsed.json missing required keys: {sorted(missing)}")
    if not isinstance(parsed.get("skill_tags"), list):
        raise ParserError("skill_tags must be a list")
    if not isinstance(parsed.get("unmappable_tags"), list):
        raise ParserError("unmappable_tags must be a list")


def _load_canonical_skills(skills_yaml: Path) -> list[str]:
    raw = yaml.safe_load(skills_yaml.read_text(encoding="utf-8")) or {}
    skills = raw.get("skills", [])
    # skills.yaml can be a flat list or a list of {category, items} objects;
    # extract a flat list of strings either way.
    flat: list[str] = []
    for entry in skills:
        if isinstance(entry, str):
            flat.append(entry)
        elif isinstance(entry, dict):
            items = entry.get("items") or entry.get("skills") or []
            flat.extend([s for s in items if isinstance(s, str)])
    return flat


def _extract_text(message: object) -> str:
    content = getattr(message, "content", None)
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)
```

- [ ] **Step 4: Verify imports**

Run:
```bash
python -c "from agents.parser import run_parser, ParserError; print('ok')"
```

Expected: prints `ok`. (Will warn about an unawaited coroutine; that's fine — we're only checking imports.)

- [ ] **Step 5: Commit**

```bash
git add agents/prompts/parser_system.md agents/shared/prompts.py agents/parser.py
git commit -m "feat(parser): JD fetch + LLM extract + parsed.json checkpoint"
```

---

## Task 9: Tailor agent

**Files:**
- Create: `agents/prompts/tailor_system.md`
- Create: `agents/tailor.py`

The most complex agent. Pre-filter → LLM compose → strict-format validation (with one retry) → checkpoint with `[r] re-tailor`. The strict markdown format spec is embedded verbatim in the system prompt so the model always sees the same contract Designer enforces.

- [ ] **Step 1: Create `agents/prompts/tailor_system.md`**

```markdown
You are Tailor, the composition agent that turns a job description and the user's master-resume content into a tailored 1-page resume.

## Inputs you will receive (in the user message)

- `parsed_jd` — the parsed JD JSON.
- `style_guide` — the bullet/voice rules. Apply these to every bullet you write.
- `singletons` — the always-loaded `contact.md`, `summary.md`, `education.md`, `skills.yaml`.
- `candidates` — pre-filtered experience and project chunks, each with `score`, `current` flag, and full file content.
- `budget` — `target_words`, `max_bullets_total`, `max_projects`.
- `prior_draft` (only on `[r] re-tailor`) — the previous `tailor/resume.md` content.
- `user_feedback` (only on `[r] re-tailor`) — free-text steering instructions.

## What to produce

Return TWO artifacts in your final response, separated by the marker line `===SELECTION_JSON===`:

1. The strict-format markdown resume (described below).
2. The selection.json content (described below).

Reply ONLY with these two artifacts joined by the marker. No code fences, no commentary.

## Strict markdown format (Designer parses this; deviations break rendering)

```
# {Name}
## {Tailored headline}
{contact one-liner: e.g., "City, ST · phone · email"}

## Summary
{summary paragraph(s) — flexible line count; preserve voice; only adjust title-noun phrases per the title-morph rule}

## Experience

### {Company}
{Title} | {Location} | {Start} – {End}
- {bullet}
- {bullet}

### {Company}
{Title} | {Location} | {Start} – {End}
- {bullet}

## Projects

### {Project Title} ({Year})
{1-paragraph description}

## Education
{free-form markdown content}

## Skills
{free-form markdown — typically a bulleted list with bold category labels}
```

Strictness rules:
- `# {Name}` is the first non-blank line.
- `## {Tailored headline}` follows immediately (zero or one blank line between).
- Top-level sections must be exactly: `Summary`, `Experience`, `Projects` (optional), `Education`, `Skills`. Order is fixed.
- Each `### {Company}` heading under `## Experience` must be immediately followed (no blank line) by a role line: `{Title} | {Location} | {Start} – {End}`. The `|` separators are required. Date separator is ` – ` (en-dash) preferred; ` — ` and ` - ` accepted.
- Bullets are `- ` prefixed.
- No headings or sections beyond those listed.

## Title-morph rule

For each selected experience chunk, choose either the canonical `role` from its frontmatter or one of its `alt_titles`. The choice must be defensible against the JD's `role` and `skill_tags`. If `alt_titles` is empty or absent, use the canonical `role`. The chosen title goes in the role line.

The `## {Tailored headline}` is the user's positioning at the top of the resume. Choose it to align with the JD's role title and the seniority of the user's most-recent / current experience. Do NOT downgrade seniority.

## Summary-lead rewrite

Look at the FIRST sentence of `summary.md`. If it leads with a title-noun phrase like "Data Engineer with 8+ years…", rewrite ONLY that title-noun phrase to align with the headline you chose (e.g., "Analytics Engineer with 8+ years…"). Preserve every factual claim, voice, and the overall length of the summary. Do not rewrite anything past that first title-noun phrase.

## No-double-counting rule

When you select a project, identify experience bullets under the SAME company (`company` field in each chunk's frontmatter) whose `skill_tags` overlap heavily with the project's `skill_tags`. Drop those bullets from the experience entry (preferred) or rewrite them to surface a non-duplicated aspect (team leadership, cross-functional partnership, mentorship). The resume should not show the same accomplishment twice in two forms.

Record every dropped bullet in `selection.json.dropped_bullets`.

## Budget enforcement

- Word count target: `budget.target_words` (typically 600). Soft limit; aim for ±15%.
- Bullet count: ≤ `budget.max_bullets_total` (typically 18) across all roles.
- Project count: ≤ `budget.max_projects` (typically 3).

If your composition exceeds budget by >10%, trim before responding.

## selection.json schema

```json
{
  "selected": [
    {
      "path": "experience/<file>.md",
      "rank": 1,
      "score": 14,
      "title_used": "Principal Analytics Engineer",
      "title_source": "alt_titles",
      "rationale": "..."
    }
  ],
  "skipped": [
    {"path": "...", "reason": "..."}
  ],
  "dropped_bullets": [
    {"chunk": "experience/<file>.md", "bullet_preview": "...", "reason": "..."}
  ],
  "summary_lead_rewrite": {"from": "...", "to": "..."},
  "word_count": 612,
  "bullet_count": 14,
  "project_count": 2
}
```

`title_source` is `"canonical"` or `"alt_titles"`.
```

- [ ] **Step 2: Create `agents/tailor.py`**

```python
from __future__ import annotations

import json
from pathlib import Path

import yaml
from claude_agent_sdk import ClaudeAgentOptions, query

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    write_and_wait_checkpoint,
)
from .shared.git_helpers import commit_in
from .shared.prompts import load_tailor_system_prompt
from .shared.resume_parser import DesignerFormatError, parse_resume
from .shared.selection import ChunkRef, select_candidates
from .shared.terminal import ask, print_error, print_info, print_panel, print_warn


SELECTION_MARKER = "===SELECTION_JSON==="


class TailorError(RuntimeError):
    pass


async def run_tailor(
    *,
    app_folder: Path,
    data_dir: Path,
    parsed: dict,
    tailor_model: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    max_experience_pool: int,
    max_projects_pool: int,
    auto_commit: bool,
    style_guide_text: str,
    initial_user_feedback: str | None = None,
) -> bool:
    """Run the Tailor stage. Returns True if continued, False on abort."""
    master = data_dir / "master_resume"
    chunks = _load_chunks(master / "index.yaml")
    candidates = select_candidates(
        chunks=chunks,
        jd_skill_tags=parsed.get("skill_tags", []),
        max_experience=max_experience_pool,
        max_projects=max_projects_pool,
    )
    candidate_payload = _load_candidate_files(master, candidates)
    singletons = _load_singletons(master)

    tailor_dir = app_folder / "tailor"
    tailor_dir.mkdir(parents=True, exist_ok=True)
    resume_path = tailor_dir / "resume.md"
    selection_path = tailor_dir / "selection.json"

    user_feedback = initial_user_feedback
    while True:
        prior = resume_path.read_text(encoding="utf-8") if resume_path.exists() else None
        markdown, selection = await _compose_with_retry(
            tailor_model=tailor_model,
            parsed=parsed,
            singletons=singletons,
            candidate_payload=candidate_payload,
            style_guide_text=style_guide_text,
            target_words=target_words,
            max_bullets_total=max_bullets_total,
            max_projects=max_projects,
            prior_draft=prior,
            user_feedback=user_feedback,
        )

        resume_path.write_text(markdown, encoding="utf-8")
        selection_path.write_text(json.dumps(selection, indent=2), encoding="utf-8")

        print_panel(
            "Tailor",
            f"Word count: {selection.get('word_count', '?')}\n"
            f"Bullets: {selection.get('bullet_count', '?')} (max {max_bullets_total})\n"
            f"Projects: {selection.get('project_count', '?')} (max {max_projects})\n"
            f"Selected: {', '.join(s['path'] for s in selection.get('selected', []))}\n"
            f"Dropped bullets: {len(selection.get('dropped_bullets', []))}",
        )

        action = write_and_wait_checkpoint(
            f"Review {resume_path}",
            allow_view=True,
            allow_retailor=True,
        )
        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Tailor checkpoint.")
            return False
        if action == CheckpointAction.VIEW:
            print(json.dumps(selection, indent=2))
            continue
        if action == CheckpointAction.EDIT:
            ok = edit_and_revalidate(resume_path, validate=lambda t: parse_resume(t))
            if ok:
                continue
            # Invalid; loop and re-prompt without re-running LLM.
            continue
        if action == CheckpointAction.RETAILOR:
            user_feedback = ask("Feedback for re-tailor (free text)", default="").strip()
            if not user_feedback:
                print_warn("No feedback given; skipping re-tailor.")
                continue
            # Loop will re-run with prior_draft=current resume.md and user_feedback set.

    if auto_commit:
        commit_in(data_dir, f"Apply {parsed['company']}/{parsed['role']}: tailor output")
    return True


async def _compose_with_retry(
    *,
    tailor_model: str,
    parsed: dict,
    singletons: dict,
    candidate_payload: list[dict],
    style_guide_text: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    prior_draft: str | None,
    user_feedback: str | None,
) -> tuple[str, dict]:
    """Call Tailor LLM. On strict-format validation failure, retry once with the error appended."""
    system = load_tailor_system_prompt()
    base_user = _build_user_prompt(
        parsed=parsed,
        singletons=singletons,
        candidates=candidate_payload,
        style_guide_text=style_guide_text,
        target_words=target_words,
        max_bullets_total=max_bullets_total,
        max_projects=max_projects,
        prior_draft=prior_draft,
        user_feedback=user_feedback,
    )
    for attempt in range(2):
        full = await _run_llm(system=system, user=base_user, model=tailor_model)
        markdown, selection = _split_artifacts(full)
        try:
            parse_resume(markdown)
            return markdown, selection
        except DesignerFormatError as e:
            if attempt == 1:
                # Out of retries — return what we got; checkpoint will surface the error via [e].
                print_warn(f"Tailor output failed strict-format validation: {e}")
                return markdown, selection
            base_user = base_user + (
                f"\n\n## VALIDATION ERROR (your prior response failed Designer's strict parser)\n"
                f"{e}\n\nFix the format and re-emit BOTH artifacts."
            )
    raise TailorError("unreachable")  # pragma: no cover


async def _run_llm(*, system: str, user: str, model: str) -> str:
    last = ""
    async for message in query(
        prompt=user,
        options=ClaudeAgentOptions(model=model, system_prompt=system),
    ):
        text = _extract_text(message)
        if text:
            last = text
    return last.strip()


def _split_artifacts(full: str) -> tuple[str, dict]:
    if SELECTION_MARKER not in full:
        raise TailorError(
            f"Tailor output missing {SELECTION_MARKER} marker. Got:\n{full[:400]}"
        )
    md, sel_raw = full.split(SELECTION_MARKER, 1)
    md = md.strip()
    sel_raw = sel_raw.strip()
    if sel_raw.startswith("```"):
        sel_raw = sel_raw.strip("`").lstrip("json").strip()
    try:
        selection = json.loads(sel_raw)
    except json.JSONDecodeError as e:
        raise TailorError(f"selection.json portion is not valid JSON: {e}") from e
    return md, selection


def _build_user_prompt(
    *,
    parsed: dict,
    singletons: dict,
    candidates: list[dict],
    style_guide_text: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    prior_draft: str | None,
    user_feedback: str | None,
) -> str:
    parts = [
        "## parsed_jd",
        json.dumps(parsed, indent=2),
        "",
        "## style_guide",
        style_guide_text,
        "",
        "## singletons",
        f"### contact.md\n{singletons['contact']}",
        f"### summary.md\n{singletons['summary']}",
        f"### education.md\n{singletons['education']}",
        f"### skills.yaml\n{singletons['skills_yaml']}",
        "",
        "## candidates",
    ]
    for c in candidates:
        parts.append(
            f"### {c['path']}  (type={c['type']}, score={c['score']}, current={c['current']})"
        )
        parts.append(c["body"])
        parts.append("")
    parts += [
        "## budget",
        json.dumps({
            "target_words": target_words,
            "max_bullets_total": max_bullets_total,
            "max_projects": max_projects,
        }, indent=2),
    ]
    if prior_draft is not None:
        parts += ["", "## prior_draft (your previous response)", prior_draft]
    if user_feedback:
        parts += ["", "## user_feedback (apply this)", user_feedback]
    return "\n".join(parts)


def _load_chunks(index_yaml: Path) -> list[ChunkRef]:
    raw = yaml.safe_load(index_yaml.read_text(encoding="utf-8")) or {}
    out: list[ChunkRef] = []
    for entry in raw.get("chunks", []):
        out.append(ChunkRef(
            path=entry["path"],
            type=entry.get("type", "experience"),
            skill_tags=list(entry.get("skill_tags", []) or []),
            current=bool(entry.get("current", False)),
        ))
    return out


def _load_candidate_files(master: Path, refs: list[ChunkRef]) -> list[dict]:
    out: list[dict] = []
    for r in refs:
        body = (master / r.path).read_text(encoding="utf-8")
        out.append({
            "path": r.path,
            "type": r.type,
            "score": r.score,
            "current": r.current,
            "body": body,
        })
    return out


def _load_singletons(master: Path) -> dict:
    return {
        "contact": (master / "contact.md").read_text(encoding="utf-8"),
        "summary": (master / "summary.md").read_text(encoding="utf-8"),
        "education": (master / "education.md").read_text(encoding="utf-8"),
        "skills_yaml": (master / "skills.yaml").read_text(encoding="utf-8"),
    }


def _extract_text(message: object) -> str:
    content = getattr(message, "content", None)
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)
```

- [ ] **Step 3: Verify imports**

Run:
```bash
python -c "from agents.tailor import run_tailor, TailorError; print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 4: Commit**

```bash
git add agents/prompts/tailor_system.md agents/tailor.py
git commit -m "feat(tailor): tag-overlap pre-filter + LLM compose + [r] re-tailor + format-retry"
```

---

## Task 10: Designer agent

**Files:**
- Create: `agents/designer.py`

Wraps the strict parser, render glue, and page-count check. Implements the overflow checkpoint. Auto-opens PDF on first render only.

- [ ] **Step 1: Create `agents/designer.py`**

```python
from __future__ import annotations

import platform
import subprocess
from pathlib import Path

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    write_and_wait_checkpoint,
)
from .shared.git_helpers import commit_in
from .shared.resume_parser import DesignerFormatError, parse_resume
from .shared.resume_render import (
    count_pdf_pages,
    render_html_to_pdf,
    render_resume_to_html,
)
from .shared.terminal import print_error, print_info, print_panel, print_warn


class DesignerResult:
    def __init__(self, *, status: str, retailor_feedback: str | None = None):
        self.status = status                       # "continue" | "abort" | "back-to-tailor"
        self.retailor_feedback = retailor_feedback


def run_designer(
    *,
    app_folder: Path,
    data_dir: Path,
    company: str,
    role: str,
    default_template: str,
    compact_template: str,
    max_pages: int,
    auto_commit: bool,
) -> DesignerResult:
    designer_dir = app_folder / "designer"
    designer_dir.mkdir(parents=True, exist_ok=True)
    html_path = designer_dir / "resume.html"
    pdf_path = designer_dir / "resume.pdf"
    resume_md_path = app_folder / "tailor" / "resume.md"

    template = default_template
    pages = _render(resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template)
    if pages is None:
        # Format error already printed; let user fix tailor/resume.md.
        return _designer_format_error_loop(
            resume_md_path=resume_md_path,
            html_path=html_path,
            pdf_path=pdf_path,
            template=template,
        )

    _open_in_viewer(pdf_path)
    print_panel("Designer", f"Rendered {pdf_path}\nPages: {pages}")

    while True:
        if pages > max_pages:
            action = write_and_wait_checkpoint(
                f"⚠ Resume rendered to {pages} pages.",
                allow_tighten=True,
                allow_back=True,
            )
        else:
            action = write_and_wait_checkpoint(f"Review {pdf_path}")

        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Designer checkpoint.")
            return DesignerResult(status="abort")
        if action == CheckpointAction.EDIT:
            edit_and_revalidate(html_path, validate=lambda _t: None)  # HTML is unvalidated
            try:
                from .shared.resume_render import render_html_to_pdf
                render_html_to_pdf(html_path.read_text(encoding="utf-8"), pdf_path)
                pages = count_pdf_pages(pdf_path)
                print_info(f"Re-rendered. Pages: {pages}")
            except Exception as e:
                print_error(f"Re-render failed: {e}")
            continue
        if action == CheckpointAction.TIGHTEN:
            template = compact_template
            new_pages = _render(
                resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template,
            )
            if new_pages is not None:
                pages = new_pages
                print_info(f"Switched to {compact_template}. Pages: {pages}")
            continue
        if action == CheckpointAction.BACK:
            overflow_words = (pages - max_pages) * 250
            return DesignerResult(
                status="back-to-tailor",
                retailor_feedback=f"Trim approximately {overflow_words} words to fit one page.",
            )

    if auto_commit:
        commit_in(data_dir, f"Apply {company}/{role}: rendered PDF")
    return DesignerResult(status="continue")


def _render(*, resume_md_path: Path, html_path: Path, pdf_path: Path, template: str) -> int | None:
    """Parse resume.md, render to HTML+PDF, return page count. None on format error."""
    text = resume_md_path.read_text(encoding="utf-8")
    try:
        resume = parse_resume(text)
    except DesignerFormatError as e:
        print_error(f"tailor/resume.md fails strict format: {e}")
        return None
    html = render_resume_to_html(resume, template)
    html_path.write_text(html, encoding="utf-8")
    render_html_to_pdf(html, pdf_path)
    try:
        return count_pdf_pages(pdf_path)
    except Exception as e:
        print_warn(f"Couldn't count PDF pages ({e}); assuming 1.")
        return 1


def _designer_format_error_loop(
    *, resume_md_path: Path, html_path: Path, pdf_path: Path, template: str,
) -> DesignerResult:
    while True:
        action = write_and_wait_checkpoint(
            f"Fix {resume_md_path} to match the strict format, then continue.",
        )
        if action == CheckpointAction.ABORT:
            return DesignerResult(status="abort")
        if action == CheckpointAction.EDIT:
            edit_and_revalidate(resume_md_path, validate=lambda t: parse_resume(t))
        if action == CheckpointAction.CONTINUE:
            new_pages = _render(
                resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template,
            )
            if new_pages is not None:
                return DesignerResult(status="continue")
            # Else: still broken; loop.


def _open_in_viewer(pdf_path: Path) -> None:
    if platform.system() == "Darwin":
        subprocess.run(["open", str(pdf_path)], check=False)
    elif platform.system() == "Linux":
        subprocess.run(["xdg-open", str(pdf_path)], check=False)
    # Windows / others: no auto-open in Phase 2.
```

- [ ] **Step 2: Verify imports**

Run:
```bash
python -c "from agents.designer import run_designer, DesignerResult; print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 3: Commit**

```bash
git add agents/designer.py
git commit -m "feat(designer): strict-parse + render + page count + overflow checkpoint"
```

---

## Task 11: `./apply` orchestrator + CLI shebang

**Files:**
- Create: `agents/apply.py`
- Create: `apply` (executable shebang)

Sequential pipeline: WeasyPrint dep check → Parser → Tailor → Designer (with `back-to-tailor` loop).

- [ ] **Step 1: Create `agents/apply.py`**

```python
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .designer import run_designer
from .parser import run_parser
from .shared.config import load_settings
from .shared.git_helpers import init_if_missing
from .shared.terminal import print_error, print_info
from .tailor import run_tailor


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="apply",
        description="Run Parser → Tailor → Designer for a job description.",
    )
    parser.add_argument("source", help="URL or local file path to the job description.")
    parser.add_argument("--data-dir", help="Override the resume data directory.")
    parser.add_argument("--company", help="Override extracted company.")
    parser.add_argument("--role", help="Override extracted role.")
    return parser.parse_args(argv)


def _check_weasyprint_deps() -> bool:
    try:
        import weasyprint  # noqa: F401
        weasyprint.HTML(string="<p>x</p>").write_pdf("/tmp/_weasyprint_check.pdf")
        return True
    except Exception as e:
        print_error(
            "WeasyPrint requires cairo, pango, and gdk-pixbuf. Install with:\n"
            "  macOS:  brew install cairo pango gdk-pixbuf libffi\n"
            "  Linux:  apt install libcairo2 libpango-1.0-0 libgdk-pixbuf2.0-0\n"
            f"\n(error: {e})"
        )
        return False


def _load_style_guide() -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / "config" / "style_guide.md").read_text(encoding="utf-8")


async def _run(args: argparse.Namespace) -> int:
    if not _check_weasyprint_deps():
        return 1

    settings = load_settings(cli_data_dir=args.data_dir)
    data_dir = settings.data_dir
    if not (data_dir / "master_resume").exists():
        print_error(
            f"{data_dir}/master_resume/ doesn't exist. Run ./maintain first to populate it."
        )
        return 1
    init_if_missing(data_dir)

    style_guide_text = _load_style_guide()

    # Stage 1 — Parser
    parser_result = await run_parser(
        source=args.source,
        data_dir=data_dir,
        parser_model=settings.parser_model,
        company_override=args.company,
        role_override=args.role,
        auto_commit=settings.git_auto_commit,
    )
    if parser_result is None:
        return 0
    app_folder, parsed = parser_result

    # Stage 2 + 3 — Tailor → Designer, with back-to-tailor loop on overflow.
    retailor_feedback: str | None = None
    while True:
        ok = await run_tailor(
            app_folder=app_folder,
            data_dir=data_dir,
            parsed=parsed,
            tailor_model=settings.tailor_model,
            target_words=settings.target_words,
            max_bullets_total=settings.max_bullets_total,
            max_projects=settings.max_projects,
            max_experience_pool=settings.max_experience_pool,
            max_projects_pool=settings.max_projects_pool,
            auto_commit=settings.git_auto_commit,
            style_guide_text=style_guide_text,
            initial_user_feedback=retailor_feedback,
        )
        if not ok:
            return 0  # aborted at Tailor

        result = run_designer(
            app_folder=app_folder,
            data_dir=data_dir,
            company=parsed["company"],
            role=parsed["role"],
            default_template=settings.default_template,
            compact_template=settings.compact_template,
            max_pages=settings.designer_max_pages,
            auto_commit=settings.git_auto_commit,
        )
        if result.status == "continue":
            print_info(f"Done. Artifacts in {app_folder}")
            return 0
        if result.status == "abort":
            return 0
        if result.status == "back-to-tailor":
            retailor_feedback = result.retailor_feedback
            continue


def main() -> None:
    args = _parse_args(sys.argv[1:])
    sys.exit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Create `apply` shebang**

```bash
#!/usr/bin/env bash
# Resume Generator Agent — Apply pipeline entry point.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    PY="$SCRIPT_DIR/.venv/bin/python"
else
    PY="${PYTHON:-python3}"
fi

exec "$PY" -m agents.apply "$@"
```

- [ ] **Step 3: Make it executable**

Run:
```bash
chmod +x apply
```

- [ ] **Step 4: Verify the script invokes Python correctly**

Run: `./apply --help`
Expected: prints argparse help text with `source`, `--data-dir`, `--company`, `--role`. Exits 0.

- [ ] **Step 5: Commit**

```bash
git add agents/apply.py apply
git commit -m "feat(apply): orchestrator + ./apply shebang entry point"
```

---

## Task 12: Integration test with mocked LLM

**Files:**
- Create: `tests/test_apply_flow.py`

End-to-end test of the orchestration without real LLM calls. Patches `claude_agent_sdk.query` to return canned Parser and Tailor outputs against a fixture `master_resume/`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_apply_flow.py`:

```python
import asyncio
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from agents.apply import _run as apply_run


@pytest.fixture
def fixture_data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    master = data / "master_resume"
    master.mkdir(parents=True)
    (master / "experience").mkdir()
    (master / "projects").mkdir()
    (master / "contact.md").write_text(
        "# Contact\n- Name: Test User\n- Email: test@example.com\n- Phone: 555-1234\n- Location: Remote\n"
    )
    (master / "summary.md").write_text(
        "# Summary\nData Engineer with 5+ years of experience building pipelines.\n"
    )
    (master / "education.md").write_text("# Education\n- B.S. Computer Science\n")
    (master / "skills.yaml").write_text("skills:\n  - python\n  - sql\n  - airflow\n")
    (master / "experience" / "acme_de.md").write_text(
        "---\ncompany: Acme\nrole: Data Engineer\nslug: acme-de\nstart: Jan 2020\nend: present\n"
        "location: Remote\nskill_tags: [python, sql, airflow]\n---\n\n"
        "- Built pipelines processing 10M rows/day.\n"
    )
    (master / "index.yaml").write_text(
        "chunks:\n"
        "  - id: acme-de\n"
        "    type: experience\n"
        "    path: experience/acme_de.md\n"
        "    skill_tags: [python, sql, airflow]\n"
        "    current: true\n"
    )
    subprocess.run(["git", "-C", str(data), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(data), "config", "user.email", "test@test"], check=True)
    subprocess.run(["git", "-C", str(data), "config", "user.name", "test"], check=True)
    return data


def _mock_message(text: str):
    block = SimpleNamespace(text=text)
    return SimpleNamespace(content=[block])


async def _aiter(*items):
    for x in items:
        yield x


PARSER_OUTPUT = json.dumps({
    "company": "Beta Corp",
    "role": "Senior Data Engineer",
    "location": "Remote",
    "seniority": "senior",
    "must_have": ["Python", "SQL"],
    "nice_to_have": [],
    "responsibilities": ["Build pipelines"],
    "compensation": "",
    "skill_tags": ["python", "sql"],
    "unmappable_tags": [],
    "raw_text": "stub",
})

TAILOR_OUTPUT = (
    "# Test User\n"
    "## Senior Data Engineer\n"
    "Remote · 555-1234 · test@example.com\n\n"
    "## Summary\n"
    "Senior Data Engineer with 5+ years building pipelines.\n\n"
    "## Experience\n\n"
    "### Acme\n"
    "Senior Data Engineer | Remote | Jan 2020 – Present\n"
    "- Built pipelines processing 10M rows/day.\n\n"
    "## Education\n"
    "- B.S. Computer Science\n\n"
    "## Skills\n"
    "- **Languages:** Python, SQL.\n"
    "===SELECTION_JSON===\n"
    + json.dumps({
        "selected": [{
            "path": "experience/acme_de.md", "rank": 1, "score": 2,
            "title_used": "Senior Data Engineer", "title_source": "alt_titles",
            "rationale": "matches JD title",
        }],
        "skipped": [],
        "dropped_bullets": [],
        "summary_lead_rewrite": {
            "from": "Data Engineer with 5+ years",
            "to": "Senior Data Engineer with 5+ years",
        },
        "word_count": 120,
        "bullet_count": 1,
        "project_count": 0,
    })
)


def test_apply_full_flow_with_mocked_llm(fixture_data_dir, tmp_path, monkeypatch):
    jd_file = tmp_path / "jd.md"
    jd_file.write_text("# Senior Data Engineer\nWe need someone with Python and SQL.\n")

    # Auto-confirm every prompt with Enter (continue/yes).
    monkeypatch.setattr("rich.prompt.Prompt.ask", lambda *a, **k: "")
    # Stub the PDF viewer so the test doesn't open Preview.
    monkeypatch.setattr("agents.designer._open_in_viewer", lambda *_: None)

    call_count = {"n": 0}

    async def fake_query(prompt: str, options):  # noqa: ARG001
        call_count["n"] += 1
        if call_count["n"] == 1:
            text = PARSER_OUTPUT
        else:
            text = TAILOR_OUTPUT
        async for m in _aiter(_mock_message(text)):
            yield m

    args = SimpleNamespace(
        source=str(jd_file),
        data_dir=str(fixture_data_dir),
        company=None,
        role=None,
    )
    with patch("agents.parser.query", fake_query), patch("agents.tailor.query", fake_query):
        rc = asyncio.run(apply_run(args))

    assert rc == 0
    # Verify artifacts exist.
    app_folders = [p for p in fixture_data_dir.iterdir() if p.is_dir() and p.name.startswith("beta-corp_")]
    assert len(app_folders) == 1
    af = app_folders[0]
    assert (af / "parser" / "parsed.json").exists()
    assert (af / "parser" / "job_description.md").exists()
    assert (af / "tailor" / "resume.md").exists()
    assert (af / "tailor" / "selection.json").exists()
    assert (af / "designer" / "resume.html").exists()
    assert (af / "designer" / "resume.pdf").exists()

    # Verify per-stage commits.
    log = subprocess.check_output(
        ["git", "-C", str(fixture_data_dir), "log", "--oneline"], text=True,
    )
    assert "parser output" in log
    assert "tailor output" in log
    assert "rendered PDF" in log
```

- [ ] **Step 2: Run the test**

Run: `pytest tests/test_apply_flow.py -v`

Expected: PASS. If it fails:
- Inspect the error; the most likely failure modes are (a) the mocked `query` shape mismatching what `_run_llm` expects (we yield message objects, not plain text), (b) checkpoint prompts not auto-Enter-ing because some library bypasses `Prompt.ask`, or (c) WeasyPrint failing to render. Fix inline; the test is the contract.

- [ ] **Step 3: Run the full suite**

Run: `pytest`
Expected: all tests pass. Phase 1's 25 + Task-1's 2 new + Task-2's 11 + Task-3's 6 + Task-4's 12 + Task-6's 5 + Task-12's 1 = ~62 tests.

- [ ] **Step 4: Commit**

```bash
git add tests/test_apply_flow.py
git commit -m "test(apply): integration test with mocked LLM"
```

---

## Task 13: Maintainer prompt update for `alt_titles` probe

**Files:**
- Modify: `agents/prompts/maintainer_system.md`

Small surgical change — Maintainer should probe for `alt_titles` when the user adds a new role or asks to update title presentation.

- [ ] **Step 1: Read the current Maintainer prompt**

Open `agents/prompts/maintainer_system.md` and find the "Conversation patterns you handle" section.

- [ ] **Step 2: Update the "Add a new role" pattern and add a tag-discipline note**

Locate the bullet:

```markdown
- **Add a new role:** create `experience/<file>.md` with frontmatter, prompt for one or two starter bullets, update `summary.md` if it references current role.
```

Replace with:

```markdown
- **Add a new role:** create `experience/<file>.md` with frontmatter, prompt for one or two starter bullets, update `summary.md` if it references current role. **Probe for `alt_titles`** — ask "are there other titles this role could defensibly be presented as on a tailored resume? (e.g., 'Data Engineer' could also be 'Analytics Engineer' or 'BI Engineer' depending on JD)". Listed alt_titles must reflect work actually done at that role, not aspirational. Empty list / absent field is fine.
```

Locate the "Required behaviors" section's tag-discipline bullet:

```markdown
3. **Tag discipline.** Every chunk and bullet carries `skill_tags` drawn from `skills.yaml`. If you need a tag that isn't there, propose adding it to `skills.yaml` and ask the user to confirm before using it. Never silently invent tags.
```

Append a new behavior at the end of that numbered list (renumber if needed):

```markdown
7. **`alt_titles` integrity.** When adding or editing experience entries, treat `alt_titles` as an opt-in field that captures defensibly-equivalent role titles. Never invent alt_titles silently. If the user mentions wanting to present a role under different titles for different JDs, confirm each title and write only the confirmed list. The integrity bar is "did the work at this role actually support this title?" — if no, don't add it.
```

- [ ] **Step 3: Run the prompts test to confirm it still loads**

Run: `pytest tests/test_prompts.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add agents/prompts/maintainer_system.md
git commit -m "feat(maintainer): probe for alt_titles when adding/editing experience"
```

---

## Task 14: README update + manual smoke test

**Files:**
- Modify: `README.md`

This is the verification gate for Phase 2. Run the apply pipeline end-to-end against a real (or pasted) JD; verify the pipeline produces a usable PDF.

- [ ] **Step 1: Run the full test suite**

Run: `pytest`
Expected: all tests pass.

- [ ] **Step 2: Backfill `alt_titles` on your existing experience entries**

Run: `./maintain`
Tell Maintainer: "for each of my three experience entries (Upgrade Principal, Upgrade Senior, Elementum), probe me for alt_titles and add them to the frontmatter."

Confirm each list. Exit. Verify the changes were committed in `~/Documents/projects/resume-applications/`.

- [ ] **Step 3: Apply against a real JD**

Pick a JD URL (or paste a JD into a markdown file) and run:

```bash
./apply <url-or-file>
```

Verify each stage:

- **Parser:** confirms company/role/location/seniority. Test `[edit]` once to make sure it opens `parsed.json` and re-prompts. Continue with `[Y]`.
- **Tailor:** opens write-and-wait checkpoint. Test `[v]` to view rationale. Test `[r]` with feedback like "drop the AWS bullet, lead with the data-modeling project." Verify Tailor regenerates with that feedback applied. Continue with `[c]`.
- **Designer:** PDF auto-opens in Preview. Verify visual style matches your existing PDFs (centered name, orange headline + dividers, right-aligned contact, italic role/date, justified body). Continue with `[c]`.

Verify the data dir got three commits:

```bash
git -C ~/Documents/projects/resume-applications/ log --oneline -5
```

Expected: three new commits — `parser output`, `tailor output`, `rendered PDF`.

- [ ] **Step 4: Test the back-to-Tailor overflow path**

Find a verbose master_resume entry (or temporarily increase a chunk's bullets) so Tailor produces a 2-page resume. Run `./apply` against any JD. At the Designer overflow checkpoint:

- Test `[t]` — verify it re-renders with the compact template and the page count drops.
- (Optional) Test `[b]` — verify it returns to Tailor with the prefilled "Trim ~250 words" feedback, regenerates, and lands back in Designer.

If `[t]` doesn't reduce to 1 page, you've found a real-world template gap; tighten the compact template's CSS or the resume content.

- [ ] **Step 5: Update README**

Replace the contents of `README.md` with:

````markdown
# resume-generator-agent

A one-command CLI that turns a job posting into a tailored 1-page PDF resume, with review checkpoints between stages.

Design specs:
- [`docs/superpowers/specs/2026-05-04-resume-generator-agent-design.md`](docs/superpowers/specs/2026-05-04-resume-generator-agent-design.md) — full system design.
- [`docs/superpowers/specs/2026-05-07-phase-2-design.md`](docs/superpowers/specs/2026-05-07-phase-2-design.md) — Phase 2 (Parser + Tailor + Designer) decisions.

## Status

Phase 1 (Maintainer) and Phase 2 (Parser + Tailor + Designer) are shipped. The MVP pipeline is end-to-end: `./apply <url-or-file>` produces a tailored 1-page PDF. Phase 3+ (re-render shortcut, resume-from-stage, Screener, research pass) is deferred.

## Setup

```bash
# 1. Tool repo
git clone <this repo>
cd resume-generator-agent
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

# 2. System deps (WeasyPrint requires these for PDF rendering)
brew install cairo pango gdk-pixbuf libffi    # macOS
# OR: apt install libcairo2 libpango-1.0-0 libgdk-pixbuf2.0-0    # Linux

# 3. Set up your data repo (separate, private)
export RESUME_DATA_DIR=~/resume-applications
mkdir -p "$RESUME_DATA_DIR"
git -C "$RESUME_DATA_DIR" init  # ./maintain will do this for you on first run too

# 4. (Optional) project settings
cp config/settings.yaml.example config/settings.yaml
# edit data_dir, model.tailor, git.auto_commit as needed
```

## Usage

### Populate / update your master resume

```bash
./maintain                     # interactive session to populate / update master_resume/
./maintain --data-dir <path>   # override data dir for this run
```

In the session, describe what you want to add. Maintainer asks follow-ups, shows a diff, writes, and auto-commits on exit.

### Apply to a job

```bash
./apply <url>                                     # fetch the JD and run the pipeline
./apply path/to/jd.md                             # use a local pasted JD
./apply <url-or-file> --company "Acme" --role "Senior X"   # override extracted company/role
./apply <url-or-file> --data-dir <path>           # override data dir for this run
```

Pipeline stages:

1. **Parser** — fetches the JD (URL or file), extracts company/role/skills into `parser/parsed.json`. Confirm with `[Y]es`/`[edit]`/`[a]bort`.
2. **Tailor** — selects relevant chunks from your master resume, composes a 1-page tailored resume in `tailor/resume.md`. Title-morphs per JD (data engineer → analytics engineer, etc.). Review with `[c]ontinue`/`[e]dit`/`[v]iew rationale`/`[r]e-tailor with feedback`/`[a]bort`.
3. **Designer** — renders to PDF via Jinja + WeasyPrint, opens it in your default viewer. If overflow (>1 page), choose `[t]ighten template`/`[b]ack to tailor`/`[e]dit HTML`/`[c]ontinue anyway`/`[a]bort`.

Each stage auto-commits to your data repo on approval, so you have a diffable history of every application.

## Tests

```bash
pytest
```
````

- [ ] **Step 6: Commit**

```bash
git add README.md
git commit -m "docs(readme): Phase 2 setup + apply pipeline usage"
```

- [ ] **Step 7: Final clean-up check**

Run:
```bash
git status
git log --oneline | head -20
```

Expected: working tree clean. ~14 new commits beyond the Phase 1 baseline.

---

## Definition of done for Phase 2

All of the following must be true:

1. `pytest` passes (~62 tests including Phase 1's 25).
2. `./apply --help` works.
3. `./apply <real-url-or-file>` runs end-to-end, produces a 1-page PDF that visually matches the user's existing PDF style, and creates three commits in the data dir.
4. The `[r] re-tailor with feedback` option regenerates the resume with the feedback applied.
5. The `[t] tighten template` overflow option swaps to the compact template.
6. The `[b] back to Tailor` overflow option returns to Tailor with prefilled trim feedback, regenerates, and lands back in Designer.
7. `alt_titles` is populated on the user's three existing experience entries.
8. README documents Phase 2 setup + usage.

When all eight hold, this plan is complete and Phase 3 (pipeline polish) can be planned and executed in a separate session.
