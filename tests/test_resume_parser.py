import pytest

from agents.shared.resume_parser import (
    DesignerFormatError,
    Resume,
    Role,
    Project,
    parse_resume,
)


VALID_RESUME = """\
# Agastya Mahi
## Principal Analytics Engineer
Bay Area, CA · (904)-616-3095 · mahi.agastya@gmail.com

## Summary
Strategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in
architecting SOX-ready data systems, canonical financial datasets, and AI-driven
internal tools.

## Experience

### Upgrade Inc.
Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present
- Architected golden datasets tracking core financial components.
- Built proof-of-concept AI tooling for non-technical stakeholders.

### Upgrade Inc.
Senior Analytics Engineer | Bay Area, CA | Apr 2018 – May 2022
- Engineered metrics layer powering executive dashboards.

### Elementum
Analytics Engineer | Mountain View, CA | Nov 2016 – Mar 2018
- Built ETL pipelines for fleet intelligence.

## Projects

### Golden Financial Datasets (2024)
Designed and own a 35-table star-schema warehouse on Redshift modeling the loan
lifecycle. Pipelines load 60M rows/day with incremental processing and validation.

## Education
- B.S. Computer Science, Some University, 2016

## Skills
- **Languages:** SQL, Python.
- **Data Engineering:** Airflow, dbt, Spark.
"""


def test_parses_full_valid_resume():
    r = parse_resume(VALID_RESUME)
    assert isinstance(r, Resume)
    assert r.name == "Agastya Mahi"
    assert r.headline == "Principal Analytics Engineer"
    assert "904" in r.contact_line
    assert "Strategic" in r.summary
    assert len(r.experience) == 3
    assert r.experience[0].company == "Upgrade Inc."
    assert r.experience[0].title == "Principal Analytics Engineer"
    assert r.experience[0].location == "Bay Area, CA"
    assert r.experience[0].start == "Jun 2022"
    assert r.experience[0].end == "Present"
    assert len(r.experience[0].bullets) == 2
    assert r.experience[0].bullets[0].startswith("Architected")
    assert len(r.projects) == 1
    assert r.projects[0].title == "Golden Financial Datasets"
    assert r.projects[0].year == "2024"
    assert "star-schema" in r.projects[0].description
    assert "Computer Science" in r.education
    assert "SQL" in r.skills


def test_summary_paragraph_count_is_flexible():
    md = VALID_RESUME.replace(
        "Strategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.",
        "First paragraph.\n\nSecond paragraph.\n\nThird paragraph.",
    )
    r = parse_resume(md)
    assert "First paragraph." in r.summary
    assert "Third paragraph." in r.summary


def test_education_section_optional():
    md = "\n".join(
        line for line in VALID_RESUME.splitlines()
        if not line.startswith("## Education")
        and not line.startswith("- B.S. Computer Science")
    )
    r = parse_resume(md)
    assert r.education == ""
    # Other sections still present and correct
    assert r.name == "Agastya Mahi"
    assert len(r.experience) == 3
    assert "SQL" in r.skills


def test_projects_section_optional():
    md = "\n".join(
        line for line in VALID_RESUME.splitlines()
        if not line.startswith("## Projects")
        and not line.startswith("### Golden Financial Datasets")
        and "star-schema warehouse" not in line
        and "Pipelines load 60M" not in line
    )
    r = parse_resume(md)
    assert r.projects == []


def test_missing_name_heading_raises():
    md = VALID_RESUME.replace("# Agastya Mahi\n", "")
    with pytest.raises(DesignerFormatError, match="line 1"):
        parse_resume(md)


def test_missing_headline_raises():
    md = VALID_RESUME.replace("## Principal Analytics Engineer\n", "")
    with pytest.raises(DesignerFormatError, match="headline"):
        parse_resume(md)


def test_more_than_one_blank_line_between_name_and_headline_raises():
    md = VALID_RESUME.replace(
        "# Agastya Mahi\n## Principal Analytics Engineer\n",
        "# Agastya Mahi\n\n\n## Principal Analytics Engineer\n",
    )
    with pytest.raises(DesignerFormatError, match="headline"):
        parse_resume(md)


def test_missing_summary_section_raises():
    md = VALID_RESUME.replace("## Summary\n", "## NotSummary\n")
    with pytest.raises(DesignerFormatError, match="Summary"):
        parse_resume(md)


def test_unknown_section_raises():
    md = VALID_RESUME.replace("## Skills", "## Hobbies")
    with pytest.raises(DesignerFormatError, match="unexpected section"):
        parse_resume(md)


def test_role_line_missing_pipes_raises():
    md = VALID_RESUME.replace(
        "Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present",
        "Principal Analytics Engineer Bay Area CA Jun 2022 Present",
        1,
    )
    with pytest.raises(DesignerFormatError, match="role line"):
        parse_resume(md)


def test_bullet_without_dash_prefix_raises():
    md = VALID_RESUME.replace(
        "- Architected golden datasets tracking core financial components.",
        "Architected golden datasets tracking core financial components.",
    )
    with pytest.raises(DesignerFormatError, match="bullet"):
        parse_resume(md)


def test_section_order_swap_raises():
    # Swap Experience and Summary.
    md = VALID_RESUME.replace(
        "## Summary\nStrategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.\n\n## Experience",
        "## Experience\n\n## Summary\nStrategic Principal Analytics Engineer with 8+ years in FinTech. Specialist in\narchitecting SOX-ready data systems, canonical financial datasets, and AI-driven\ninternal tools.",
    )
    with pytest.raises(DesignerFormatError, match="order"):
        parse_resume(md)


def test_em_dash_and_en_dash_both_accepted_in_role_dates():
    md_em = VALID_RESUME  # contains – (en-dash)
    md_hyphen = VALID_RESUME.replace(" – ", " - ")
    r_em = parse_resume(md_em)
    r_hy = parse_resume(md_hyphen)
    assert r_em.experience[0].end == "Present"
    assert r_hy.experience[0].end == "Present"


def test_duplicate_projects_section_raises():
    md = VALID_RESUME + "\n## Projects\n\n### Another (2025)\nDescription.\n"
    with pytest.raises(DesignerFormatError, match="duplicate section"):
        parse_resume(md)


def test_empty_name_raises():
    md = VALID_RESUME.replace("# Agastya Mahi", "# ")
    with pytest.raises(DesignerFormatError, match="name"):
        parse_resume(md)


def test_empty_headline_raises():
    md = VALID_RESUME.replace("## Principal Analytics Engineer", "## ")
    with pytest.raises(DesignerFormatError, match="headline"):
        parse_resume(md)


def test_empty_project_year_raises():
    md = VALID_RESUME.replace(
        "### Golden Financial Datasets (2024)",
        "### Golden Financial Datasets ()",
    )
    with pytest.raises(DesignerFormatError, match="year"):
        parse_resume(md)


def test_role_line_error_includes_line_number():
    md = VALID_RESUME.replace(
        "Principal Analytics Engineer | Bay Area, CA | Jun 2022 – Present",
        "Principal Analytics Engineer Bay Area CA",
        1,
    )
    with pytest.raises(DesignerFormatError) as exc:
        parse_resume(md)
    msg = str(exc.value)
    assert "role line" in msg
    assert "line " in msg  # has a real line number, not "line 0"
