# Phase 2 — Parser + Tailor + Designer

**Date:** 2026-05-07
**Status:** Draft for implementation
**Author:** agmahi (with Claude)
**Builds on:** [`2026-05-04-resume-generator-agent-design.md`](./2026-05-04-resume-generator-agent-design.md)

## Goal

Ship the end-to-end apply pipeline: `./apply <url-or-file>` produces a tailored, one-page PDF resume from a job description, with review checkpoints between stages. Phase 1 (Maintainer) already populates `master_resume/`; Phase 2 turns that source-of-truth into a per-application artifact.

**Done = the user can apply to a real job end-to-end and the output is good enough to send.**

## Changes from the 2026-05-04 design

This spec lifts Phase 2 from the parent design and pins down decisions that were left open or have shifted since real-data validation:

1. **Title-morphing.** Tailor can present an experience entry under an alternative title (e.g., "Analytics Engineer" instead of canonical "Data Engineer") when the JD points that way. Implemented via a per-experience `alt_titles` frontmatter field.
2. **Summary-lead rewrite.** When Tailor picks an alt-title direction, it rewrites the title-noun phrase in `summary.md`'s opening line to align — preserving all factual claims, voice, and length. Result lands in `tailor/resume.md`; never writes back to `master_resume/`.
3. **`[r] re-tailor with feedback` pulled forward** from Phase 3 into Phase 2 MVP. Free-text feedback steers composition; selection pre-filter is unchanged.
4. **`domain_tags` and `role_tags` dropped** from the master resume model. Real Phase-1 data only populated `skill_tags`; with five chunks all in data-engineering, the extra taxonomies wouldn't disambiguate anything. Selection score is now skill-tag overlap only. Schema can be re-extended in Phase 3+ if real applications surface domain-specific selection mistakes.
5. **Tailor → Designer contract is strict-but-fail-loud markdown** (option C from brainstorm). Structural strictness (section markers, role-line shape) only; content within sections (paragraph counts, bullet counts) flexible. Failures surface clear `DesignerFormatError` messages with line numbers.
6. **Tailor model = Opus 4.7.** Composition + style-guide adherence + alt-title judgment is the pipeline's quality bottleneck; this is the one place to spend.
7. **`industry` parenthetical not added** to schema. The visible "(FinTech)" / "(Supply Chain)" annotations from prior hand-tailored resumes are dropped in Phase 2.
8. **HTML template models the user's existing PDF style** (centered name + tailored headline in `#c53030` orange, right-aligned contact block, orange `ㅡㅡㅡ` dividers, italic role/date sub-line, justified body, circle bullets).

## Master resume schema — only addition: `alt_titles`

Optional list on **experience** chunk frontmatter. Empty/absent means "use canonical title only."

```yaml
---
company: Upgrade Inc.
role: Principal Data Engineer       # canonical (unchanged)
alt_titles:                          # NEW — defensible alternatives
  - Principal Analytics Engineer
  - Senior BI Engineer
location: San Francisco, CA
start: Jun 2022
end: present
skill_tags: [redshift, airflow, ...]
---
```

**Integrity bar.** Listed alt_titles must reflect work actually done at that role; not aspirational. Maintainer probes for alt_titles on new entries (same probe-and-confirm pattern used for `skill_tags`).

**Backfill.** Existing experience files (3 entries today) are backfilled in a one-time Maintainer session post-Phase-2 ship. Not a code task.

**Other artifacts unchanged.** Projects, skills, contact, education, summary keep current schemas. `index.yaml` keeps only `skill_tags` per chunk; `domain_tags` and `role_tags` are not added.

## Parser

**Input.** First positional arg to `./apply`. Auto-detected:

- Starts with `http://` or `https://` → URL. Fetch via `httpx` (10s timeout, follow redirects, normal User-Agent), strip to text via `beautifulsoup4`.
- Otherwise → local file path. Read as UTF-8. Markdown / plain text expected; PDFs out of scope (paste workaround).

**Extraction.** One Claude call with **Sonnet 4.6**. Prompt receives the raw JD text plus the canonical `skills.yaml` content. Instructed to map JD requirements to the closest existing tags and surface unmappable ones as a warning list — never invent tags. This bridge is what makes Tailor's downstream tag-overlap selection deterministic.

**`parsed.json` contract.**

```json
{
  "company": "Acme Corp",
  "role": "Senior Backend Engineer",
  "location": "Remote / NYC",
  "seniority": "senior",
  "source": {"type": "url", "value": "https://..."},
  "fetched_at": "2026-05-07T22:00:00Z",
  "must_have": ["Python", "5+ years backend"],
  "nice_to_have": ["..."],
  "responsibilities": ["..."],
  "compensation": "...",
  "skill_tags": ["python", "postgres", "distributed-systems"],
  "unmappable_tags": ["proprietary-framework-x"],
  "raw_text": "..."
}
```

- `source.type` is `"url"` or `"file"`.
- `seniority` ∈ `intern | junior | mid | senior | staff | principal | manager | director | unknown`.
- `skill_tags` are drawn from `skills.yaml`; any item the model couldn't confidently map lands in `unmappable_tags` as a warning, not a tag.
- No `domain_tags`.

**App folder slug.** Created at `<data_dir>/<slug>/`. Slug = `<company-slug>_<role-slug>_YYYYMMDD` — e.g., `acme_senior-backend-engineer_20260507`. Slugify rule: lowercase, ASCII-only, spaces and punctuation → `-`, collapse repeats. **Same-day collisions** suffix with `_2`, `_3` (Phase-2 stopgap; resume-from-stage in Phase 3 supersedes this).

**Overrides.** `--company "Acme Corp"` and `--role "Senior Backend Engineer"` flags. If extraction returns empty / low-confidence company or role, Parser prompts the user to fill them in before continuing.

**Outputs.**
- `parser/job_description.md` — full extracted JD text (grep-able, audit trail).
- `parser/parsed.json` — structured contract.

**Checkpoint — terminal-only.** Shows `company / role / location / seniority`, count of skill_tags matched, and any unmappable warnings. Prompts `[Y/n/edit/abort]`. `edit` opens `parsed.json` in `$EDITOR`. Enter = `Y`.

**Auto-commit.** After approval: `Apply <Company>/<Role>: parser output`.

**Errors.**
- Network failure → exit cleanly with "couldn't fetch <url>; paste the JD into a file and pass that path instead."
- Empty / low-content extraction → show extracted-text length, prompt for manual `--company` / `--role` and confirm continuation.

## Tailor

**Inputs.**
- `parser/parsed.json` (the JD).
- `master_resume/index.yaml` (chunk registry).
- `master_resume/skills.yaml` (validates Tailor's tag references; never extends).
- `master_resume/contact.md`, `summary.md`, `education.md` (always loaded — small, always rendered).
- Candidate experience and project chunks selected by tag overlap (see below).

**Selection — deterministic pre-filter (no LLM).** For each chunk in `index.yaml`:

```
score = | chunk.skill_tags ∩ parsed.skill_tags |
```

Take top-N per type from `settings.yaml`: `max_experience: 12`, `max_projects: 6`. **Always include `current: true` experience chunks** regardless of score — the user is currently doing this work and it must be on the resume. Final selection is the LLM's job over this narrowed pool.

**Composition — one Claude call (Opus 4.7).** Prompt receives:
- Parsed JD (full structure).
- Candidate chunk files (full content), each tagged with `score` and `current` flag.
- Always-loaded singletons (contact, summary, education) and `skills.yaml` for tag-vocab lookup.
- `config/style_guide.md` (the same one Maintainer uses).
- Budget: `target_words: 600`, `max_bullets_total: 18`, `max_projects: 3`.
- The strict markdown format spec (so output is parseable by Designer; see below).
- **Title-morph instructions.** For each selected experience chunk, choose either canonical `role` or one of its `alt_titles`. The choice must be defensible against the JD's `role` and `skill_tags`. Empty/absent alt_titles → use canonical.
- **Summary-lead rewrite instructions.** Rewrite the leading title-noun phrase of `summary.md` to align with the chosen title direction; preserve all factual claims, voice, and length.
- **No-double-counting rule.** When a project is selected, identify experience bullets under the same company whose `skill_tags` overlap heavily with the project's `skill_tags`; drop them (preferred) or rewrite to surface a non-duplicated aspect (team leadership, cross-functional partnership). Record dropped bullets in `selection.json` rationale.

**Outputs.**

`tailor/selection.json` — audit trail:

```json
{
  "selected": [
    {
      "path": "experience/upgrade_principal-data-engineer.md",
      "rank": 1,
      "score": 14,
      "title_used": "Principal Analytics Engineer",
      "title_source": "alt_titles",
      "rationale": "JD emphasizes analytics-engineering, kimball, data-warehousing — all matched. alt_title chosen because JD title is 'Senior Analytics Engineer'."
    },
    {
      "path": "projects/upgrade-golden-datasets.md",
      "rank": 2,
      "score": 9,
      "rationale": "..."
    }
  ],
  "skipped": [
    {"path": "experience/elementum_data-engineer.md", "reason": "older + lower skill overlap; bumped for project showing recent analytics-engineering"}
  ],
  "dropped_bullets": [
    {"chunk": "experience/upgrade_principal-data-engineer.md", "bullet_preview": "Built application-funnel datasets…", "reason": "duplicates upgrade-golden-datasets project scope"}
  ],
  "summary_lead_rewrite": {
    "from": "Data Engineer with 8 years…",
    "to": "Analytics Engineer with 8 years…"
  },
  "word_count": 612,
  "bullet_count": 14,
  "project_count": 2
}
```

`tailor/resume.md` — the strict-format markdown Designer parses.

### Strict markdown format spec

Required structural elements (parser fails loud on deviation); content within sections is flexible.

```markdown
# {Name}
## {Tailored headline}
{contact one-liner: e.g., "City, ST · phone · email"}

## Summary
{summary paragraph(s) — any prose, line count flexible}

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
{1-paragraph description; line count flexible}

## Education
{free-form markdown content}

## Skills
{free-form markdown — typically a bulleted list with bold category labels}
```

**Strictness rules:**
- `# {Name}` must be the first non-blank line.
- `## {Tailored headline}` must follow `# {Name}` (zero or one blank line between is allowed; two or more is a format error).
- Top-level sections must use exactly these names: `Summary`, `Experience`, `Projects` (optional), `Education`, `Skills`. Order is fixed.
- Each `### {Company}` heading under `## Experience` must be immediately followed (no blank line) by a role line in the format `{Title} | {Location} | {Start} – {End}` (em-dash or en-dash both accepted; `|` separators required).
- Bullets must be `- ` prefixed.
- No headings or sections beyond those listed.

**Same-company adjacent role grouping.** Tailor outputs each role as its own `### {Company}` block with its own role line and bullets. The HTML template detects adjacent same-company entries at render time and groups them under one company heading with stacked role rows. The strict markdown contract does NOT enforce grouping; that's a presentation concern.

### Checkpoint — write-and-wait

After write, terminal shows: word count, bullet count, project count, plus a 1-line preview of each selected chunk and any dropped bullets. Options:

- `[c] continue` (Enter = c) → proceed to Designer.
- `[e] edit` → opens `tailor/resume.md` in `$EDITOR`. On save, re-validates against the strict format; warns and offers re-edit if malformed.
- `[v] view rationale` → prints `selection.json` rationale, skipped reasons, and dropped bullets.
- `[r] re-tailor with feedback` → prompts for free-text feedback (e.g., "drop the AWS bullet, lead with cost-savings"). Re-runs the Tailor LLM call with the prior `selection.json` and feedback prepended as `## User feedback on prior draft`. Overwrites `tailor/resume.md` and `tailor/selection.json`. Returns to this checkpoint.
- `[a] abort` → exits; partial files remain on disk.

**Re-tailor scope.** `[r]` steers composition only. The deterministic pre-filter (tag overlap, current-rule, top-N pool) is **not** re-run with different parameters in Phase 2 — the candidate pool stays fixed across re-tailors. Adjusting pool sizes per feedback is deferred to Phase 3.

**Auto-commit.** After approval (whether `[c]` or `[r]` followed by `[c]`): `Apply <Company>/<Role>: tailor output`. User edits made via `[e]` are included in the commit.

### Errors

- Tailor LLM returns markdown that fails strict-format validation → retry once with the validator error appended to the prompt. If retry also fails, write what we got and surface the error in the checkpoint with `[e]` to fix manually.
- Selected chunk path doesn't exist in `master_resume/` (LLM hallucination) → drop from `selected`, log to `selection.json` warnings, continue.
- Word/bullet/project budget exceeded by >10% → warn at the checkpoint, do not block.

## Designer

Deterministic stage — no LLM call. Mechanical pipeline: parse → render → validate.

**Inputs.** `tailor/resume.md` only.

**Pipeline.**

1. **Strict-format parser** (hand-written, ~80 lines) — converts `tailor/resume.md` into a typed Python object:

   ```python
   @dataclass
   class Role:
       company: str
       title: str
       location: str
       start: str
       end: str
       bullets: list[str]

   @dataclass
   class Project:
       title: str
       year: str
       description: str

   @dataclass
   class Resume:
       name: str
       headline: str
       contact_line: str
       summary: str
       experience: list[Role]      # flat list; template groups same-company adjacents
       projects: list[Project]
       education: str               # raw markdown
       skills: str                  # raw markdown
   ```

   Validates section ordering, required headings, role-line shape. Fails loud:
   `DesignerFormatError("expected '{Title} | {Location} | {Start} – {End}' on line N, got: <line>")`.

2. **Jinja render** — `templates/resume.html` consumes the typed object. Single-file template; CSS embedded. Output: `designer/resume.html`.

3. **WeasyPrint render** — `weasyprint.HTML('designer/resume.html').write_pdf('designer/resume.pdf')`.

4. **Page count** via `pypdf`.

**Templates (vendored, both ship in Phase 2).**

- `templates/resume.html` — default. Faithful to the user's existing PDF style: centered name; tailored headline in `#c53030`; right-aligned contact block (location, phone in `#c53030`, email as blue link); orange `ㅡㅡㅡ` divider before each major section; bold company name; italic role + right-aligned italic dates; circle bullets; justified body; sans-serif throughout. Letter page, ~0.6in × 0.7in margins, 10pt body.
- `templates/resume_compact.html` — same look with tightened line-height and margins, slightly smaller body font; used on overflow.

Templates are vendored, not generated on first run. The user edits `templates/resume.html` directly to customize.

**Auto-open behavior.** On first render, `open` (macOS) launches the PDF in the OS default viewer. macOS Preview auto-reloads on file change, so subsequent re-renders don't re-open.

**Checkpoint — write-and-wait.** Options:

- `[c] continue` (Enter = c) → end of pipeline; auto-commit; print summary.
- `[e] edit HTML` → opens `designer/resume.html` in `$EDITOR`. On save, automatically re-renders PDF and re-counts pages. Returns to checkpoint.
- `[a] abort`.

**One-page enforcement.** If `pages > settings.designer.max_pages`:

```
⚠ Resume rendered to 2 pages. What now?
  [t] tighten template (swap to compact and re-render)
  [b] back to Tailor with 'trim ~N words' feedback
  [e] edit HTML manually
  [c] continue anyway
  [a] abort
```

- `[t]` re-renders with `templates/resume_compact.html`, re-counts, returns to this checkpoint.
- `[b]` returns to Tailor's checkpoint with feedback prefilled as `"Trim approximately {overflow_words} words to fit one page."` where `overflow_words ≈ (pages - 1) * 250`. Tailor re-runs, then comes back through Designer.
- `[e]` edits HTML; on save, re-render + re-count.

**Auto-commit.** After approval: `Apply <Company>/<Role>: rendered PDF`. Stages `designer/resume.html` and `designer/resume.pdf`.

**Errors.**
- `DesignerFormatError` from strict parser → surface line number and offending text; offer `[e]` to fix `tailor/resume.md` and re-run Designer (no need to re-run Tailor).
- WeasyPrint missing system deps detected at startup of `./apply` (not at Designer time):

  ```
  WeasyPrint requires cairo, pango, and gdk-pixbuf. Install with:
    macOS:  brew install cairo pango gdk-pixbuf libffi
    Linux:  apt install libcairo2 libpango-1.0-0 libgdk-pixbuf2.0-0
  ```

  Exit code 1.
- `$EDITOR` non-blocking (e.g., `code` without `-w`) → after spawn, prompt "press Enter when done editing" as fallback.
- PDF page count fails → log warning, skip overflow check, continue.

## Orchestration — `./apply`

Mirror of `./maintain`: shebang at repo root pointing at `python3 -m agents.apply`. Sequential pipeline; no state machine yet (resume-from-stage is Phase 3).

**CLI surface (Phase 2).**

```bash
./apply <url-or-file>
./apply <url-or-file> --data-dir <path>
./apply <url-or-file> --company "Acme Corp" --role "Senior Backend Engineer"
```

`--restart`, `--abort-clean`, `./apply screen` are deferred.

**Flow inside `agents.apply.main()`:**

1. Parse args, load settings, resolve `data_dir`.
2. Run `_check_weasyprint_deps()` — fail loud and exit if missing.
3. Detect input type (URL vs file).
4. **Stage 1 — Parser:**
   - Generate slug; create `<data_dir>/<slug>/` (suffix `_2`/`_3` on collision).
   - Fetch + extract → write `parser/parsed.json` and `parser/job_description.md`.
   - Run terminal checkpoint.
   - On `[a]` exit; on `[edit]` reopen `parsed.json`; on `[Y]` auto-commit and continue.
5. **Stage 2 — Tailor:**
   - Pre-filter chunks (tag overlap + current rule).
   - Call Opus → write `tailor/selection.json` and `tailor/resume.md`.
   - Validate `tailor/resume.md` against the strict format; one retry on failure.
   - Run write-and-wait checkpoint. `[r]` re-tailors with feedback; `[e]` opens editor; `[c]` continues.
   - Auto-commit on continue.
6. **Stage 3 — Designer:**
   - Strict-parse markdown → Jinja → WeasyPrint → page count.
   - Auto-open PDF on first render.
   - Run write-and-wait checkpoint. Overflow path adds `[t]` and `[b]` (back-to-Tailor) options.
   - `[b]` re-runs Stage 2 with prefilled trim feedback, then re-runs Stage 3.
   - Auto-commit on continue.
7. Print summary: artifact paths, commit hashes, page count.

## Configuration

`config/settings.yaml` updates:

```yaml
data_dir: ~/Documents/projects/resume-applications

model:
  default: claude-sonnet-4-6
  parser: claude-sonnet-4-6
  tailor: claude-opus-4-7           # NEW
  # commit_message: claude-haiku-... # optional, not wired in Phase 2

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

git:
  auto_commit: true
```

`Settings` dataclass (`agents/shared/config.py`) **gains** the following fields (existing `data_dir`, `model`, `git_auto_commit` are retained unchanged):

```python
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
```

All resolve via the same precedence (settings.yaml → defaults). No new env vars.

## Auto-commit policy in `<data_dir>/`

| Trigger | Commit message |
|---|---|
| Parser stage approved | `Apply <Company>/<Role>: parser output` |
| Tailor stage approved | `Apply <Company>/<Role>: tailor output` |
| Designer stage approved | `Apply <Company>/<Role>: rendered PDF` |

Commits happen *after* user approval, so `[e]`-edits are included. Aborts make no commit.

## New files

```
agents/apply.py                          # orchestrator entry
agents/parser.py                         # Parser stage
agents/tailor.py                         # Tailor stage
agents/designer.py                       # Designer stage (deterministic)
agents/shared/jd_fetch.py                # httpx + bs4 helpers
agents/shared/selection.py               # tag-overlap pre-filter
agents/shared/resume_parser.py           # strict markdown → Resume
agents/shared/resume_render.py           # Jinja + WeasyPrint glue
agents/shared/checkpoints.py             # write-and-wait helpers (extends terminal.py)
agents/prompts/parser_system.md          # Parser system prompt
agents/prompts/tailor_system.md          # Tailor system prompt (format spec + title-morph + summary-rewrite + no-double-count)
templates/resume.html                    # default (matches existing PDF style)
templates/resume_compact.html            # tighter variant
apply                                    # shebang entry, mirrors ./maintain
tests/test_selection.py
tests/test_resume_parser.py
tests/test_slug.py
tests/test_apply_flow.py                 # orchestration with mocked LLM
```

## Dependencies

`pyproject.toml` adds:

```toml
"httpx>=0.27",
"beautifulsoup4>=4.12",
"weasyprint>=62",
"pypdf>=4.0",
"jinja2>=3.1",
```

System deps (cairo, pango, gdk-pixbuf, libffi) documented in README. macOS install: `brew install cairo pango gdk-pixbuf libffi`.

## Testing strategy

Heavy unit coverage on deterministic logic (no LLM):

- `test_slug.py` — slugify rules, collision suffixes (`_2`, `_3`), URL vs file detection.
- `test_selection.py` — tag-overlap scoring, top-N truncation, `current: true` always-include rule.
- `test_resume_parser.py` — golden-file tests: a valid `tailor/resume.md` parses to expected `Resume`; six malformed inputs each raise `DesignerFormatError` with a useful line number. The linchpin module; aim for high coverage.
- Schema shape tests for `parsed.json` and `selection.json` (presence/types of required keys).
- Auto-commit message formatting.

Light integration tests with mocked LLM:

- `test_apply_flow.py` — patch `claude_agent_sdk.query` and `ClaudeSDKClient.query` with canned responses; run a full `./apply` against a fake JD file and a fixture `master_resume/`; assert files appear in expected paths and commits happen at expected points. Validates orchestration glue, not LLM output quality.

Out of scope:

- LLM extraction / composition quality (iterate via real applications).
- WeasyPrint render fidelity (visual check by opening the PDF).
- Network-dependent URL fetches in CI (unit tests mock httpx).

## Rollout

After Phase 2 ships, the user runs (in order):

1. `pip install -e ".[dev]"` to pull new deps.
2. `brew install cairo pango gdk-pixbuf libffi` on macOS (one-time).
3. `./maintain` — short session backfilling `alt_titles` on the three existing experience entries.
4. First `./apply <url>` against a real JD; iterate on Tailor prompt based on output.

## Out of scope (deferred to later phases)

- **Phase 3:** resume-from-stage detection, `--restart`, `--abort-clean`, an explicit `[r] re-render` keyboard shortcut for the Designer checkpoint (Phase 2 already auto-re-renders on `[e]` save; this is the additional explicit shortcut), candidate-pool resizing on re-tailor feedback.
- **Phase 4:** Screener (`./apply screen <app-folder>`).
- **Phase 5:** Research pass (`--research`).

## Risks

1. **Tailor prompt quality is the bottleneck.** Title-morph and no-double-count rules are net-new vs the parent design and will need iteration on real applications. Mitigation: `selection.json` records every choice with rationale, so prompt iteration is evidence-driven.
2. **Strict markdown parser brittleness on user `[e]` edits.** Mitigation: parser fails loud with line numbers; user can re-edit. Re-validation runs after every save.
3. **WeasyPrint system deps.** Mitigation: startup check + clear install message.
4. **Same-day collision suffixes (`_2`, `_3`) are crude.** Mitigation: Phase 3's resume-from-stage replaces this; acceptable temporary.
