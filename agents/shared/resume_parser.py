"""Strict markdown parser for tailor/resume.md.

The Designer agent emits a tailored resume in a fixed markdown grammar; this
module parses it into a typed `Resume` dataclass and fails loud (with a line
number when possible) on any structural deviation. The parser is intentionally
unforgiving: silent normalisation would let bad output reach the rendered PDF.
"""

from __future__ import annotations

from dataclasses import dataclass, field


REQUIRED_ORDER = ["Summary", "Experience", "Skills"]
OPTIONAL_SECTIONS = {"Projects", "Education"}
ALL_KNOWN_SECTIONS = set(REQUIRED_ORDER) | OPTIONAL_SECTIONS


class DesignerFormatError(ValueError):
    """Raised when tailor/resume.md doesn't match the strict format."""


@dataclass(frozen=True)
class Role:
    company: str
    title: str
    location: str
    start: str
    end: str
    bullets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Project:
    title: str
    year: str
    description: str


@dataclass(frozen=True)
class Resume:
    name: str
    headline: str
    contact_line: str
    summary: str
    experience: list[Role]
    projects: list[Project]
    education: str
    skills: str


def _err(line_no: int, msg: str) -> DesignerFormatError:
    return DesignerFormatError(f"line {line_no}: {msg}")


def _err_global(msg: str) -> DesignerFormatError:
    return DesignerFormatError(msg)


def parse_resume(text: str) -> Resume:
    """Parse a tailored resume in the Designer's strict markdown grammar.

    Raises DesignerFormatError on any structural deviation, with a 1-indexed
    line number when one can be attributed.
    """
    lines = text.splitlines()

    # 1. Name (first non-blank line).
    cursor = 0
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    if cursor >= len(lines) or not lines[cursor].startswith("# "):
        raise _err(cursor + 1, "expected '# {Name}' as first non-blank line")
    name_line_no = cursor + 1
    name = lines[cursor][2:].strip()
    if not name:
        raise _err(name_line_no, "name (after '# ') must not be empty")
    cursor += 1

    # 2. Headline (zero or one blank line, then '## {Headline}').
    blanks = 0
    while cursor < len(lines) and not lines[cursor].strip():
        blanks += 1
        cursor += 1
    if blanks > 1 or cursor >= len(lines) or not lines[cursor].startswith("## "):
        raise _err(
            cursor + 1,
            "expected '## {Tailored headline}' after name (zero or one blank line)",
        )
    # Disambiguate: if this '## ' is one of the known section names, headline is missing.
    headline_line_no = cursor + 1
    headline_candidate = lines[cursor][3:].strip()
    if headline_candidate in ALL_KNOWN_SECTIONS:
        raise _err(
            headline_line_no,
            "expected '## {Tailored headline}' before any section heading",
        )
    if not headline_candidate:
        raise _err(headline_line_no, "headline (after '## ') must not be empty")
    headline = headline_candidate
    cursor += 1

    # 3. Contact line (first non-blank line after headline).
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    if cursor >= len(lines):
        raise _err(cursor + 1, "expected contact line after headline")
    contact_line = lines[cursor].strip()
    cursor += 1

    # 4. Sections — top-level '## ' headings in required order, with optional Projects.
    sections: dict[str, list[str]] = {}
    section_order: list[str] = []
    section_line_no: dict[str, int] = {}
    while cursor < len(lines):
        line = lines[cursor]
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading not in ALL_KNOWN_SECTIONS:
                raise _err(cursor + 1, f"unexpected section '## {heading}'")
            if heading in sections:
                raise _err(cursor + 1, f"duplicate section '## {heading}'")
            sections[heading] = []
            section_order.append(heading)
            section_line_no[heading] = cursor + 1
            cursor += 1
            while cursor < len(lines) and not lines[cursor].startswith("## "):
                sections[heading].append(lines[cursor])
                cursor += 1
        elif line.startswith("# "):
            raise _err(cursor + 1, "unexpected top-level '# ' heading after name")
        else:
            cursor += 1

    # 5. Validate required sections are present and ordered.
    for required in REQUIRED_ORDER:
        if required not in sections:
            raise _err_global(f"missing required section '## {required}'")
    expected_filtered = [s for s in section_order if s in REQUIRED_ORDER]
    if expected_filtered != REQUIRED_ORDER:
        raise _err_global(
            "section order is wrong; expected Summary -> Experience -> "
            "(Projects) -> Education -> Skills"
        )
    if "Projects" in section_order:
        order = section_order
        i_proj = order.index("Projects")
        i_exp = order.index("Experience")
        if i_proj < i_exp:
            raise _err_global("Projects section must appear after Experience")
        if "Education" in section_order:
            i_edu = order.index("Education")
            if i_proj > i_edu:
                raise _err_global("Projects section must appear before Education")
        if "Skills" in section_order:
            i_skills = order.index("Skills")
            if i_proj > i_skills:
                raise _err_global("Projects section must appear before Skills")
    if "Education" in section_order:
        i_edu = section_order.index("Education")
        i_exp = section_order.index("Experience")
        if i_edu < i_exp:
            raise _err_global("Education section must appear after Experience")
        if "Skills" in section_order:
            i_skills = section_order.index("Skills")
            if i_edu > i_skills:
                raise _err_global("Education section must appear before Skills")

    summary = "\n".join(sections["Summary"]).strip()
    experience = _parse_experience(sections["Experience"], section_line_no["Experience"])
    projects = _parse_projects(
        sections.get("Projects", []),
        section_line_no.get("Projects", 0),
    )
    education = "\n".join(sections.get("Education", [])).strip()
    skills = "\n".join(sections["Skills"]).strip()

    return Resume(
        name=name,
        headline=headline,
        contact_line=contact_line,
        summary=summary,
        experience=experience,
        projects=projects,
        education=education,
        skills=skills,
    )


def _parse_experience(section_lines: list[str], section_start: int) -> list[Role]:
    roles: list[Role] = []
    i = 0
    # section_lines[k] corresponds to absolute line section_start + 1 + k.
    while i < len(section_lines):
        line = section_lines[i]
        if not line.startswith("### "):
            i += 1
            continue
        company_line_no = section_start + 1 + i
        company = line[4:].strip()
        # Next line must be the role line — no blank line between '### Company' and role line.
        i += 1
        if i >= len(section_lines) or not section_lines[i].strip():
            raise _err(
                company_line_no,
                f"role line must immediately follow '### {company}' with no blank line",
            )
        role_line_no = section_start + 1 + i
        role_line = section_lines[i].strip()
        title, location, start, end = _parse_role_line(role_line, role_line_no)
        i += 1
        bullets: list[str] = []
        while i < len(section_lines) and not section_lines[i].startswith("### "):
            l = section_lines[i]
            if not l.strip():
                i += 1
                continue
            if not l.startswith("- "):
                raise _err(
                    section_start + 1 + i,
                    f"bullet under '### {company}' must start with '- ', got: {l!r}",
                )
            bullets.append(l[2:].strip())
            i += 1
        roles.append(
            Role(
                company=company,
                title=title,
                location=location,
                start=start,
                end=end,
                bullets=bullets,
            )
        )
    return roles


def _parse_role_line(line: str, line_no: int) -> tuple[str, str, str, str]:
    parts = [p.strip() for p in line.split("|")]
    if len(parts) != 3:
        raise _err(
            line_no,
            f"role line must be '{{Title}} | {{Location}} | {{Start}} - {{End}}', got: {line!r}",
        )
    title, location, dates = parts
    # Accept en-dash, em-dash, or hyphen between dates.
    for sep in (" – ", " — ", " - "):
        if sep in dates:
            start, end = dates.split(sep, 1)
            return title, location, start.strip(), end.strip()
    raise _err(
        line_no,
        f"role line dates must use ' – ', ' — ', or ' - ' separator, got: {dates!r}",
    )


def _parse_projects(section_lines: list[str], section_start: int) -> list[Project]:
    projects: list[Project] = []
    i = 0
    while i < len(section_lines):
        line = section_lines[i]
        if not line.startswith("### "):
            i += 1
            continue
        heading_line_no = section_start + 1 + i
        heading = line[4:].strip()
        # Expected: '{Title} ({Year})'
        if not heading.endswith(")") or "(" not in heading:
            raise _err(
                heading_line_no,
                f"project heading must be '{{Title}} ({{Year}})', got: {heading!r}",
            )
        title, year_paren = heading.rsplit("(", 1)
        title = title.strip()
        year = year_paren.rstrip(")").strip()
        if not year:
            raise _err(
                heading_line_no,
                f"project heading year must not be empty in: {heading!r}",
            )
        # Description: subsequent lines until next ### or end.
        i += 1
        desc_lines: list[str] = []
        while i < len(section_lines) and not section_lines[i].startswith("### "):
            desc_lines.append(section_lines[i])
            i += 1
        description = "\n".join(desc_lines).strip()
        projects.append(Project(title=title, year=year, description=description))
    return projects
