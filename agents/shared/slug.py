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
