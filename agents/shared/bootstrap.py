from __future__ import annotations

from pathlib import Path

INDEX_YAML = "chunks: []\n"
SKILLS_YAML = "skills: []\n"

CONTACT_MD = """# Contact

- Name:
- Email:
- Phone:
- Location:
- Links:
  -
"""

SUMMARY_MD = """# Summary

_One- to two-sentence positioning statement. Maintainer will help you write this._
"""

EDUCATION_MD = """# Education

- Degree, Institution, Year
"""


def ensure_master_resume_skeleton(data_dir: Path) -> bool:
    """Create `<data_dir>/master_resume/` with empty stubs if it doesn't exist.

    Returns True if the skeleton was created, False if it already existed.
    """
    master = data_dir / "master_resume"
    if master.exists():
        return False
    master.mkdir(parents=True)
    (master / "experience").mkdir()
    (master / "projects").mkdir()
    (master / "index.yaml").write_text(INDEX_YAML)
    (master / "skills.yaml").write_text(SKILLS_YAML)
    (master / "contact.md").write_text(CONTACT_MD)
    (master / "summary.md").write_text(SUMMARY_MD)
    (master / "education.md").write_text(EDUCATION_MD)
    return True
