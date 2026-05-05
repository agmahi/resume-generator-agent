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
