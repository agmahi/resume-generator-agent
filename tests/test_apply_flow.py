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
