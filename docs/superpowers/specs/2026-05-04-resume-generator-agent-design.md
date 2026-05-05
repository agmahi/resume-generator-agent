# Resume Generator Agent — Design

**Date:** 2026-05-04
**Status:** Draft for implementation
**Author:** agmahi (with Claude)

## Goal

A one-command CLI pipeline that takes a job posting (URL or pasted file) and produces a tailored, one-page PDF resume — with review checkpoints between stages so the user keeps editorial control. A separate Maintainer command keeps the master resume current. An opt-in Screener generates first-draft answers to common screening questions.

## Non-goals

- Multi-tenant / hosted service. This is a personal CLI for a single user.
- Scraping bot-protected sites (LinkedIn, Indeed). Workaround is a paste-to-file flow.
- Tracking application status, recruiter contacts, or interview pipelines.
- A web UI. Terminal + editor + PDF viewer is the entire interaction surface.

## Architecture overview

Two repositories, separated by data sensitivity:

```
resume-generator-agent/         # the tool — shareable, public-friendly
├── apply                       # CLI entry: pipeline + screener subcommand
├── maintain                    # CLI entry: Maintainer-only session
├── agents/
│   ├── parser.py
│   ├── tailor.py
│   ├── designer.py
│   ├── screener.py
│   ├── maintainer.py
│   └── shared/                 # SDK client setup, prompts, review helpers, git helpers
├── templates/
│   ├── resume.html             # default Jinja + CSS template
│   └── resume_compact.html     # tighter spacing variant for overflow
├── config/
│   ├── screening_questions.yaml
│   ├── settings.yaml.example
│   └── style_guide.md          # bullet-style rules used by Maintainer + Tailor
└── .env.example

resume-applications/            # user data — private repo, separate
├── master_resume/
│   ├── index.yaml              # tag index over chunks
│   ├── contact.md
│   ├── summary.md
│   ├── experience/
│   │   └── <company>_<role>.md
│   ├── projects/
│   │   └── <slug>.md
│   ├── education.md
│   └── skills.yaml
└── <company>_<role>_YYYYMMDD/
    ├── parser/
    │   ├── job_description.md
    │   └── parsed.json
    ├── tailor/
    │   ├── selection.json
    │   └── resume.md
    ├── designer/
    │   ├── resume.html
    │   └── resume.pdf
    ├── questions.txt           # optional, user-supplied (per-application)
    └── screener/               # only created if Screener is run
        ├── answers.md
        └── research.md         # only if --research
```

`questions.txt` lives at the application-folder root (not inside `screener/`) so the user can drop it there before running Screener — and so it's clearly an input rather than a generated output.

The tool repo finds the data dir via this precedence:
1. `--data-dir <path>` CLI flag
2. `RESUME_DATA_DIR` env var
3. `data_dir:` in `config/settings.yaml`
4. Default: `~/resume-applications/`

The data repo is a git repo. Maintainer and the apply pipeline auto-commit at well-defined points so the user gets a clean, diffable history of resume changes and applications.

## CLI surface

```bash
./apply <url-or-file>                  # Parser → Tailor → Designer (with checkpoints)
./apply <url-or-file> --restart        # force fresh run, ignoring existing stage outputs
./apply <url-or-file> --abort-clean    # discard partial outputs and exit on abort
./apply <url-or-file> \
  --company "Acme Corp" --role "Senior Backend Engineer"   # overrides for ambiguous file pastes
./apply <url-or-file> --data-dir <path>  # override data dir for this run

./apply screen <app-folder>            # run Screener on an existing application folder
./apply screen <app-folder> --research # same, with company research pass

./maintain                              # interactive Maintainer session
./maintain --data-dir <path>            # override data dir for this run
```

`--restart`, `--abort-clean`, and `[r]` re-tailor land in Phase 3, not the MVP. The CLI surface above shows the final shape; what's available per phase is documented in the **Implementation phases** section.

Shorthand: `<app-folder>` may be a relative path inside `RESUME_DATA_DIR` (e.g., `acme_senior_be_20260504`) or an absolute path.

## Stack

- Python 3.11+
- Claude Agent SDK for Python — drives the LLM-using agents (Parser, Tailor, Screener, Maintainer). Designer is deterministic (no LLM call): markdown → Jinja HTML → WeasyPrint PDF.
- `httpx` + `beautifulsoup4` — JD fetching and HTML-to-text
- `weasyprint` — HTML/CSS to PDF (system deps: `cairo`, `pango` via Homebrew on macOS)
- `pypdf` — page count after render
- `jinja2` — HTML template rendering
- `pyyaml` — index / config files
- `rich` — terminal formatting and prompts
- `gitpython` (or shell-out to `git`) — auto-commit in data repo

## Master resume model

Hybrid: chunked markdown files + a YAML index. Source of truth is `master_resume/`.

### Index (`master_resume/index.yaml`)

```yaml
chunks:
  - path: experience/acme_senior_pm.md
    type: experience
    role_tags: [pm, product]
    skill_tags: [roadmap, stakeholder-management, sql]
    domain_tags: [b2b-saas]
    current: true
  - path: projects/vector_search.md
    type: project
    skill_tags: [python, embeddings, postgres, semantic-search]
    domain_tags: [ai, search]
```

The index is the lookup Tailor uses to avoid loading every chunk for every run. Tag overlap with the parsed JD selects candidate chunks; only those candidates' file contents are loaded into the LLM call.

### Skills (`master_resume/skills.yaml`)

Canonical, deduplicated skill list. The single source of valid `skill_tags`. Maintainer proposes new skills explicitly when adding a chunk that mentions one.

### Experience chunk file

```markdown
---
company: Acme Corp
role: Senior Product Manager
location: NYC
start: 2023-04
end: present
role_tags: [pm, product]
skill_tags: [roadmap, sql, stakeholder-management]
domain_tags: [b2b-saas]
---

## Bullets

- {action verb + scope + measurable impact} <!-- skill_tags: [...] -->
- ...
```

Each bullet may carry inline `skill_tags` to allow finer-grained selection by Tailor (some bullets in a role are more relevant than others).

### Project chunk file

```markdown
---
slug: vector-search-knowledge-base
title: Vector Search over 1.2M Internal Docs
year: 2025
links:
  - https://github.com/...
skill_tags: [python, embeddings, postgres, semantic-search]
domain_tags: [ai, search]
---

{1–2 paragraph description, including measurable impact and your specific role}
```

## Data flow

```
┌─────────┐    parser/      ┌────────┐    tailor/      ┌──────────┐
│ Parser  │ ──parsed.json──►│ Tailor │ ──resume.md────►│ Designer │
└─────────┘                 └────────┘                 └──────────┘
                                                              │
                                                       designer/resume.pdf

  (separate, opt-in: ./apply screen <folder>)
                                ┌──────────┐
  parser/parsed.json + master ─►│ Screener │─► screener/answers.md
                                └──────────┘
```

### `parsed.json` contract (Parser → Tailor & Screener)

```json
{
  "company": "Acme Corp",
  "role": "Senior Backend Engineer",
  "location": "Remote / NYC",
  "seniority": "senior",
  "source": {"type": "url", "value": "https://..."},
  "fetched_at": "2026-05-04T22:00:00Z",
  "must_have": ["Python", "5+ years backend", "..."],
  "nice_to_have": ["..."],
  "responsibilities": ["..."],
  "compensation": "...",
  "skill_tags": ["python", "postgres", "distributed-systems"],
  "domain_tags": ["b2b-saas"],
  "raw_text": "..."
}
```

- `source.type` is `"url"` or `"file"`.
- `seniority` is one of `intern | junior | mid | senior | staff | principal | manager | director | unknown`.
- `skill_tags` and `domain_tags` are **canonical tags** drawn from `master_resume/skills.yaml` and the union of `domain_tags` already used in `index.yaml`. Parser receives both the raw JD text and these canonical lists, and is instructed to map JD requirements to the closest existing tags (and surface unmappable ones as warnings, not new tags). This is the bridge that makes Tailor's tag-overlap selection deterministic.

### `selection.json` contract (Tailor → Designer; also reused by Screener)

```json
{
  "selected": [
    {"path": "experience/acme_senior_pm.md", "rank": 1, "rationale": "..."},
    {"path": "projects/vector_search.md", "rank": 2, "rationale": "..."}
  ],
  "skipped": [
    {"path": "experience/old_intern.md", "reason": "irrelevant seniority"}
  ],
  "word_count": 612,
  "bullet_count": 14,
  "project_count": 2
}
```

The rationale field is what makes the system auditable: every choice can be inspected.

## Agents

### Parser

- **Input:** URL or local file path (with optional `--company` / `--role` overrides for ambiguous pastes).
- **Process:** fetch via `httpx`, strip to text via `beautifulsoup4`, send to Claude with an extraction prompt that returns the `parsed.json` schema. If the input path doesn't yield a confident company/role, prompt the user before continuing.
- **Output:** `parser/job_description.md` (full extracted JD), `parser/parsed.json` (structured).
- **Checkpoint:** terminal prompt with company/role/location confirmation. `[Y/n/edit/abort]`.

### Tailor

- **Input:** `parser/parsed.json` + `master_resume/index.yaml` + candidate chunk files (selected by tag overlap).
- **Tag-overlap selection (deterministic, pre-LLM):** for each chunk in `index.yaml`, compute `score = |chunk.skill_tags ∩ parsed.skill_tags| + 0.5 * |chunk.domain_tags ∩ parsed.domain_tags|`. Take the top N chunks (default `N = 12 experience + 6 projects`, configurable). Always include `current: true` experience chunks regardless of score. This narrows the LLM context to a manageable set; final selection is then made by the LLM.
- **Process:** Claude is given the parsed JD, the candidate chunks, and a composition prompt with the 1-page word/bullet/project budget from `settings.yaml`. Returns ranked selection + composed markdown resume.
- **Output:** `tailor/selection.json`, `tailor/resume.md`.
- **Checkpoint:** write-and-wait. Options: `[e]` edit in `$EDITOR`, `[v]` view selection rationale, `[r]` re-tailor with natural-language feedback, `[c]` continue, `[a]` abort.
- **The `[r]` re-tailor option** takes free-text feedback ("drop AWS bullet, lead with cost-savings project") and re-runs Tailor with that as additional context. This is the primary editing mechanism.

### Designer

- **Input:** `tailor/resume.md`.
- **Process:** parse markdown → render through a Jinja HTML template (default: `templates/resume.html`) → run WeasyPrint → count pages with `pypdf`.
- **Output:** `designer/resume.html`, `designer/resume.pdf`.
- **One-page enforcement:** if `pages > settings.designer.max_pages`, the checkpoint surfaces a warning with options `[t]` tighten template (swap to `resume_compact.html`), `[b]` back to Tailor with "trim ~N words" feedback, `[e]` edit HTML, `[c]` continue anyway, `[a]` abort.
- **Auto-open behavior:** opens the PDF in the OS default viewer on first render. macOS Preview auto-reloads on file change, so re-renders don't re-open.
- **Editor flow:** `[e]` edit HTML → on save, automatically re-render PDF. The HTML is the editable artifact; user-saved edits to `tailor/resume.md` would not propagate, so we steer the user toward the HTML for visual tweaks at this stage.

### Screener (opt-in)

- **Trigger:** `./apply screen <app-folder>`. Never runs as part of the default pipeline.
- **Input:** `<app-folder>/parser/parsed.json` + relevant `master_resume/` chunks (preferring those listed in `<app-folder>/tailor/selection.json` so answers are consistent with the sent resume) + question list + optional research data.
- **Question list assembly:** `config/screening_questions.yaml` (defaults) + `<app-folder>/questions.txt` if present, **always appended** in that order. To remove a default, edit the yaml; to add company-specific ones, drop a `questions.txt` in the folder.
- **Research pass (`--research`):** fetch `<company>.com/about`, careers page, and one recent news/blog page. Save as `screener/research.md`. The fetched content is included in answer-generation context.
- **Output:** `screener/answers.md`, structured with one `## Question` heading per answer.
- **Checkpoint:** write-and-wait. Options: `[e]` edit, `[r]` regenerate with feedback, `[c]` done.

### Maintainer (`./maintain`)

- **Mode:** interactive conversational session via the Claude Agent SDK with file-system tools (`read`, `write`, `glob`) and a git-commit tool.
- **Conversation patterns** (system prompt covers all):
  - Add a new project: probe for stack, role, scope, impact, links → write `projects/<slug>.md` → update `index.yaml` → update `skills.yaml` if new skills surfaced.
  - Add a bullet to an existing role: identify file → probe for impact → append bullet → update tags.
  - Update an existing bullet: locate by description → diff → write.
  - Add a new role: create `experience/<file>.md` → update `summary.md` if it references current role.
  - Update skills, contact, education: edit the relevant file.
- **Style enforcement:** every bullet must follow the rule "action verb + scope + measurable impact." Maintainer probes for missing impact metrics before writing. Tags drawn only from `skills.yaml`; new tags are confirmed with the user before being added.
- **Diff gate:** every write is shown as a diff and confirmed before disk write.
- **Auto-commit:** after the session ends with any writes, Maintainer git-commits with a summarizing message.

## Review checkpoints

Hybrid UX: terminal prompts for short decisions, write-and-wait for substantial content.

### Editor resolution

`$EDITOR` env var → `code -w` if VS Code is on PATH → `nano` fallback. The `-w` (or equivalent) blocking flag is required so the agent waits for save+close.

### Universal shortcuts

- Pressing Enter alone at any prompt = the most common action (`Y` or `c`).
- `[a] abort` is always available; partial files remain on disk unless `--abort-clean` was passed.

### Resume-from-stage detection

When `./apply <url>` is run a second time and detects existing stage outputs:

```
parser/ already complete (parsed 2026-05-04T22:00).
Resume from Tailor stage? [Y/n/restart]
```

`--restart` flag bypasses this and forces a fresh run.

## Auto-commit policy in `resume-applications/`

| Trigger | Commit message format |
|---|---|
| Maintainer adds a project | `Maintainer: add project <slug>` |
| Maintainer updates a bullet | `Maintainer: update <role> bullet on <skill>` |
| Maintainer edits skills | `Maintainer: skills update` |
| Maintainer edits contact/education/summary | `Maintainer: update <file>` |
| Parser stage completes (post-checkpoint) | `Apply <Company>/<Role>: parser output` |
| Tailor stage completes (post-checkpoint) | `Apply <Company>/<Role>: tailor output` |
| Designer stage completes (post-checkpoint) | `Apply <Company>/<Role>: rendered PDF` |
| Screener stage completes (post-checkpoint) | `Apply <Company>/<Role>: screening answers` |

Commits happen *after* the user approves the checkpoint, so user edits made during review are included in the commit. If user aborts, no commit is made.

## Configuration

`config/settings.yaml` (user-customizable):

```yaml
data_dir: ~/resume-applications

model:
  default: claude-opus-4-7
  parser: claude-sonnet-4-6      # cheaper for extraction
  designer: claude-sonnet-4-6    # no LLM call needed for rendering, listed for future use

tailor:
  target_words: 600
  max_bullets_total: 18
  max_projects: 3
  candidate_pool:
    max_experience: 12   # top-N experience chunks loaded into LLM context
    max_projects: 6      # top-N project chunks loaded into LLM context

designer:
  max_pages: 1
  default_template: resume.html
  compact_template: resume_compact.html

screener:
  target_length_words: 150
  voice: "professional, conversational, first person, no buzzwords"

git:
  auto_commit: true              # set false to opt out of auto-commit
```

`config/screening_questions.yaml`:

```yaml
questions:
  - "Why this company?"
  - "Why this role?"
  - "Tell me about yourself"
  - "Why are you looking now / why leaving your current role?"
  - "What are you looking for in your next role?"
  - "What questions do you have for us?"
```

`config/style_guide.md`: bullet-style rules used by Maintainer (when writing) and Tailor (when composing). Single source of voice/style truth.

## Error handling

- **Network failure during Parser fetch** → fall back to "paste the JD into a file and pass that path as the argument instead" instructions, exit cleanly. Input is auto-detected: argument starting with `http://` or `https://` is a URL, otherwise treated as a local file path.
- **Malformed JD page (extraction returns empty)** → show raw text length, ask user to confirm + supply company/role manually.
- **Empty or missing `master_resume/`** → exit with "run `./maintain` first to populate your master resume."
- **WeasyPrint missing system dependencies** → detect at startup, print install instructions for macOS (`brew install cairo pango gdk-pixbuf libffi`) and Linux.
- **Editor not blocking** (e.g., VS Code launched without `-w`) → after spawn, prompt "press Enter when done editing" as a fallback so the pipeline doesn't proceed before the user finishes.
- **Git auto-commit fails** (uncommitted unrelated changes in data repo) → warn but do not block; the agent's writes are on disk and the user can commit manually.

## Implementation phases

The five phases below are the decomposition of this design into separately shippable units. **Each phase is its own implementation plan** — the writing-plans step that follows this spec targets Phase 1 first; later phases each get their own plan when prior phases are working in real use.

### Phase 1 — Scaffolding + Maintainer

Goal: enable populating `master_resume/`.

- Repo skeleton, `pyproject.toml`, dependencies.
- `config/settings.yaml.example`, data-dir resolution.
- Claude Agent SDK client setup, shared prompt utilities.
- Terminal helpers (rich-based prompts, write-and-wait helper, editor spawn).
- `./maintain` command — interactive session with file tools + git-commit tool.
- System prompt + style guide that enforces bullet style and tag discipline.

**Done = user spends a real session populating `master_resume/`.**

### Phase 2 — Parser + Tailor + Designer (the core pipeline)

Goal: end-to-end one-command pipeline producing a tailored 1-page PDF.

- `./apply <url-or-file>` orchestration with three stages.
- Parser: fetch + extract + JSON-schema validation + terminal checkpoint.
- Tailor: index-driven chunk selection + composition + write-and-wait checkpoint.
- Designer: Jinja → WeasyPrint → page-count check + write-and-wait checkpoint with overflow handling.
- Per-stage auto-commit in `resume-applications/`.

**Done = MVP. User can apply to a real job end-to-end.**

### Phase 3 — Pipeline polish

Goal: pleasant repeated use.

- `[r] re-tailor with feedback` (the killer feature).
- `[r] re-render` after manual HTML edits.
- Resume-from-stage detection; `--restart` flag.
- `--abort-clean` flag.
- Better error messages for the common failure modes above.

### Phase 4 — Screener

Goal: opt-in screening prep.

- `./apply screen <app-folder>` command.
- Default `screening_questions.yaml` + per-folder `questions.txt` append behavior.
- Reuse Tailor's `selection.json` to keep answer content consistent with the sent resume.
- Voice/length controls from `settings.yaml`.
- Write-and-wait checkpoint with `[r] regenerate with feedback`.

### Phase 5 — Research pass

Goal: better "why this company" answers.

- `--research` flag on `apply screen`.
- Fetch about page + careers page + one recent news source.
- Save to `screener/research.md` (transparent, editable, included in answer context).

## YAGNI cuts (explicitly out of v1)

- Multiple resume templates beyond default + compact.
- LinkedIn / Indeed scraping; file-paste workaround is sufficient.
- Automated tests of LLM output (iterate via real use).
- Database / vector index for chunk retrieval; tag-based lookup is enough until ~100+ chunks.
- Caching of fetched JDs.
- Multiple master_resume profiles; single master + tags handles dual-purpose use cases.
- Cover letter generation (Screener answers cover the same ground).

## Risks

1. **Tailor prompt quality is make-or-break.** Realistic estimate: ~1 week of real applications before prompts are dialed in. Mitigation: every Tailor run records selection rationale to `selection.json`, which makes prompt iteration evidence-driven rather than guesswork.
2. **WeasyPrint install gotchas on macOS.** Mitigation: README documents `brew install` step; Designer detects missing system deps at startup with a clear remediation message.
3. **Bootstrapping `master_resume/` is slow.** Realistic estimate: 30–60 minutes of Maintainer conversation to capture a typical career history. Mitigation: this is a one-time cost; subsequent updates are short single-topic sessions.
4. **Job sites change layouts.** Mitigation: Parser is prompt-based extraction over plain text, not selector-based. Layout drift in any one job board is absorbed by the LLM.
5. **One-page constraint sometimes fights senior candidates.** Mitigation: `settings.yaml` is the user's lever; the constraint is enforced by config, not hardcoded.

## Open questions deferred to implementation

- Exact prompt wording for each agent — written during Phase 1 and 2, iterated on real use.
- Whether to vendor a default `resume.html` template or generate a starter one on first run.
- Whether to include `--data-dir` per-command or only via env/config (leaning: support the flag everywhere for testing).
