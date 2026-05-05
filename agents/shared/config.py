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
        model=(raw.get("model") or {}).get("default", "claude-opus-4-7"),
        git_auto_commit=(raw.get("git") or {}).get("auto_commit", True),
    )
