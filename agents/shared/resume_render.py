from __future__ import annotations

import html
import re
from itertools import groupby
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .resume_parser import Resume, Role


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATES_DIR = _PROJECT_ROOT / "templates"


def _group_experience_by_company(experience: list[Role]) -> list[tuple[str, list[Role]]]:
    """Group adjacent same-company entries; preserve original order."""
    groups: list[tuple[str, list[Role]]] = []
    for company, roles in groupby(experience, key=lambda r: r.company):
        groups.append((company, list(roles)))
    return groups


def _markdown_to_html(md: str) -> str:
    """Render small markdown blocks (education, skills, contact) to HTML.

    We use a tiny inline renderer to avoid a heavy markdown dep:
    - bullets ('- ' lines) → <ul><li>...</li></ul>
    - **bold** → <strong>...</strong>
    - bullet/paragraph mix supported.
    """
    html_lines: list[str] = []
    in_list = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if not line:
            # Skip blank lines — they shouldn't break out of an open list.
            continue
        if line.startswith("- "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            content = html.escape(line[2:], quote=False)
            content = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", content)
            html_lines.append(f"<li>{content}</li>")
        else:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            content = html.escape(line, quote=False)
            content = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", content)
            html_lines.append(f"<div>{content}</div>")
    if in_list:
        html_lines.append("</ul>")
    return "\n".join(html_lines)


def _contact_to_html(contact_line: str) -> str:
    """Render the dot/separator-style contact line into the right-side block.

    Splits on '·' or '|' and renders each segment as its own <div>.
    Phone (digits-heavy segment) gets the .phone class; email gets a mailto link.
    """
    parts = [p.strip() for p in re.split(r"[·|]", contact_line) if p.strip()]
    out: list[str] = []
    for p in parts:
        if "@" in p:
            escaped = html.escape(p, quote=True)
            out.append(f'<div><a href="mailto:{escaped}">{escaped}</a></div>')
        elif sum(c.isdigit() for c in p) >= 6:
            escaped = html.escape(p, quote=False)
            out.append(f'<div class="phone">{escaped}</div>')
        else:
            escaped = html.escape(p, quote=False)
            out.append(f"<div>{escaped}</div>")
    return "\n".join(out)


def render_resume_to_html(resume: Resume, template_name: str) -> str:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template(template_name)
    return template.render(
        name=resume.name,
        headline=resume.headline,
        contact_html=_contact_to_html(resume.contact_line),
        summary=resume.summary,
        experience_grouped=_group_experience_by_company(resume.experience),
        projects=resume.projects,
        education_html=_markdown_to_html(resume.education),
        skills_html=_markdown_to_html(resume.skills),
    )


def render_html_to_pdf(html: str, pdf_path: Path) -> None:
    from weasyprint import HTML
    HTML(string=html, base_url=str(_TEMPLATES_DIR)).write_pdf(str(pdf_path))


def count_pdf_pages(pdf_path: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(pdf_path)).pages)
