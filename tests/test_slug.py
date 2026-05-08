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
