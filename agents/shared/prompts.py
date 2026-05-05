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
