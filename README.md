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
