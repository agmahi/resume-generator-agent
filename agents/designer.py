from __future__ import annotations

import platform
import subprocess
from pathlib import Path

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    write_and_wait_checkpoint,
)
from .shared.git_helpers import commit_in, stage_all
from .shared.resume_parser import DesignerFormatError, parse_resume
from .shared.resume_render import (
    count_pdf_pages,
    render_html_to_pdf,
    render_resume_to_html,
)
from .shared.terminal import print_error, print_info, print_panel, print_warn


class DesignerResult:
    def __init__(self, *, status: str, retailor_feedback: str | None = None):
        self.status = status                       # "continue" | "abort" | "back-to-tailor"
        self.retailor_feedback = retailor_feedback


def run_designer(
    *,
    app_folder: Path,
    data_dir: Path,
    company: str,
    role: str,
    default_template: str,
    compact_template: str,
    max_pages: int,
    auto_commit: bool,
) -> DesignerResult:
    designer_dir = app_folder / "designer"
    designer_dir.mkdir(parents=True, exist_ok=True)
    html_path = designer_dir / "resume.html"
    pdf_path = designer_dir / "resume.pdf"
    resume_md_path = app_folder / "tailor" / "resume.md"

    template = default_template
    pages = _render(resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template)
    if pages is None:
        recovered = _wait_for_format_fix(
            resume_md_path=resume_md_path,
            html_path=html_path,
            pdf_path=pdf_path,
            template=template,
        )
        if recovered is None:
            return DesignerResult(status="abort")
        pages = recovered

    _open_in_viewer(pdf_path)
    print_panel("Designer", f"Rendered {pdf_path}\nPages: {pages}")

    while True:
        if pages > max_pages:
            action = write_and_wait_checkpoint(
                f"⚠ Resume rendered to {pages} pages.",
                allow_tighten=True,
                allow_back=True,
            )
        else:
            action = write_and_wait_checkpoint(f"Review {pdf_path}")

        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Designer checkpoint.")
            return DesignerResult(status="abort")
        if action == CheckpointAction.EDIT:
            edit_and_revalidate(html_path, validate=lambda _t: None)  # HTML is unvalidated
            try:
                render_html_to_pdf(html_path.read_text(encoding="utf-8"), pdf_path)
                pages = count_pdf_pages(pdf_path)
                print_info(f"Re-rendered. Pages: {pages}")
            except Exception as e:
                print_error(f"Re-render failed: {e}")
            continue
        if action == CheckpointAction.TIGHTEN:
            template = compact_template
            new_pages = _render(
                resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template,
            )
            if new_pages is not None:
                pages = new_pages
                msg = (
                    f"Switched to compact template (tighter margins, smaller body, less line spacing). "
                    f"Pages: {pages}. "
                )
                if pages > max_pages:
                    msg += r"If still over budget, choose \[b] to ask Tailor to trim text."
                else:
                    msg += r"Within budget — choose \[c] to continue."
                print_info(msg)
            continue
        if action == CheckpointAction.BACK:
            overflow_words = (pages - max_pages) * 250
            return DesignerResult(
                status="back-to-tailor",
                retailor_feedback=f"Trim approximately {overflow_words} words to fit one page.",
            )

    if auto_commit:
        stage_all(data_dir)
        commit_in(data_dir, f"Apply {company}/{role}: rendered PDF")
    return DesignerResult(status="continue")


def _render(*, resume_md_path: Path, html_path: Path, pdf_path: Path, template: str) -> int | None:
    """Parse resume.md, render to HTML+PDF, return page count. None on format error."""
    text = resume_md_path.read_text(encoding="utf-8")
    try:
        resume = parse_resume(text)
    except DesignerFormatError as e:
        print_error(f"tailor/resume.md fails strict format: {e}")
        return None
    html = render_resume_to_html(resume, template)
    html_path.write_text(html, encoding="utf-8")
    render_html_to_pdf(html, pdf_path)
    try:
        return count_pdf_pages(pdf_path)
    except Exception as e:
        print_warn(f"Couldn't count PDF pages ({e}); assuming 1.")
        return 1


def _wait_for_format_fix(
    *, resume_md_path: Path, html_path: Path, pdf_path: Path, template: str,
) -> int | None:
    """Block until the user fixes tailor/resume.md and a render succeeds.

    Returns the page count on success; None if the user aborts.
    """
    while True:
        action = write_and_wait_checkpoint(
            f"Fix {resume_md_path} to match the strict format, then continue.",
        )
        if action == CheckpointAction.ABORT:
            return None
        if action == CheckpointAction.EDIT:
            edit_and_revalidate(resume_md_path, validate=lambda t: parse_resume(t))
            continue
        if action == CheckpointAction.CONTINUE:
            new_pages = _render(
                resume_md_path=resume_md_path, html_path=html_path, pdf_path=pdf_path, template=template,
            )
            if new_pages is not None:
                return new_pages
            # else: still broken, loop and re-prompt


def _open_in_viewer(pdf_path: Path) -> None:
    if platform.system() == "Darwin":
        subprocess.run(["open", str(pdf_path)], check=False)
    elif platform.system() == "Linux":
        subprocess.run(["xdg-open", str(pdf_path)], check=False)
    # Windows / others: no auto-open in Phase 2.
