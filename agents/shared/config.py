from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_DATA_DIR = Path.home() / "resume-applications"
SETTINGS_PATH = Path(__file__).resolve().parents[2] / "config" / "settings.yaml"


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
