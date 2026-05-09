from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .designer import run_designer
from .parser import run_parser
from .shared.config import load_settings
from .shared.git_helpers import init_if_missing
from .shared.terminal import print_error, print_info
from .tailor import run_tailor


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="apply",
        description="Run Parser → Tailor → Designer for a job description.",
    )
    parser.add_argument("source", help="URL or local file path to the job description.")
    parser.add_argument("--data-dir", help="Override the resume data directory.")
    parser.add_argument("--company", help="Override extracted company.")
    parser.add_argument("--role", help="Override extracted role.")
    return parser.parse_args(argv)


def _check_weasyprint_deps() -> bool:
    try:
        import weasyprint  # noqa: F401
        weasyprint.HTML(string="<p>x</p>").write_pdf("/tmp/_weasyprint_check.pdf")
        return True
    except Exception as e:
        print_error(
            "WeasyPrint requires cairo, pango, and gdk-pixbuf. Install with:\n"
            "  macOS:  brew install cairo pango gdk-pixbuf libffi\n"
            "  Linux:  apt install libcairo2 libpango-1.0-0 libgdk-pixbuf2.0-0\n"
            f"\n(error: {e})"
        )
        return False


def _load_style_guide() -> str:
    root = Path(__file__).resolve().parents[1]
    return (root / "config" / "style_guide.md").read_text(encoding="utf-8")


async def _run(args: argparse.Namespace) -> int:
    if not _check_weasyprint_deps():
        return 1

    settings = load_settings(cli_data_dir=args.data_dir)
    data_dir = settings.data_dir
    if not (data_dir / "master_resume").exists():
        print_error(
            f"{data_dir}/master_resume/ doesn't exist. Run ./maintain first to populate it."
        )
        return 1
    init_if_missing(data_dir)

    style_guide_text = _load_style_guide()

    # Stage 1 — Parser
    parser_result = await run_parser(
        source=args.source,
        data_dir=data_dir,
        parser_model=settings.parser_model,
        company_override=args.company,
        role_override=args.role,
        auto_commit=settings.git_auto_commit,
    )
    if parser_result is None:
        return 0
    app_folder, parsed = parser_result

    # Stage 2 + 3 — Tailor → Designer, with back-to-tailor loop on overflow.
    retailor_feedback: str | None = None
    target_words = settings.target_words
    max_bullets_total = settings.max_bullets_total
    max_projects = settings.max_projects
    designer_template = settings.default_template
    while True:
        ok = await run_tailor(
            app_folder=app_folder,
            data_dir=data_dir,
            parsed=parsed,
            tailor_model=settings.tailor_model,
            target_words=target_words,
            max_bullets_total=max_bullets_total,
            max_projects=max_projects,
            max_experience_pool=settings.max_experience_pool,
            max_projects_pool=settings.max_projects_pool,
            auto_commit=settings.git_auto_commit,
            style_guide_text=style_guide_text,
            initial_user_feedback=retailor_feedback,
        )
        if not ok:
            return 0  # aborted at Tailor

        result = run_designer(
            app_folder=app_folder,
            data_dir=data_dir,
            company=parsed["company"],
            role=parsed["role"],
            default_template=designer_template,
            compact_template=settings.compact_template,
            max_pages=settings.designer_max_pages,
            auto_commit=settings.git_auto_commit,
        )
        if result.status == "continue":
            print_info(f"Done. Artifacts in {app_folder}")
            return 0
        if result.status == "abort":
            return 0
        if result.status == "back-to-tailor":
            retailor_feedback = result.retailor_feedback
            continue
        if result.status == "tighten-retailor":
            # Tighten budget + swap template for the next designer pass.
            target_words = max(320, int(target_words * 0.7))
            max_bullets_total = max(8, int(max_bullets_total * 0.7))
            max_projects = 1
            designer_template = settings.compact_template
            retailor_feedback = result.retailor_feedback
            continue


def main() -> None:
    args = _parse_args(sys.argv[1:])
    sys.exit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
