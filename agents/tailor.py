from __future__ import annotations

import json
from pathlib import Path

import yaml
from claude_agent_sdk import ClaudeAgentOptions, query

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    write_and_wait_checkpoint,
)
from .shared.git_helpers import commit_in, stage_all
from .shared.prompts import load_tailor_system_prompt
from .shared.resume_parser import DesignerFormatError, parse_resume
from .shared.selection import ChunkRef, select_candidates
from .shared.terminal import ask, make_status, print_error, print_info, print_panel, print_warn


SELECTION_MARKER = "===SELECTION_JSON==="


class TailorError(RuntimeError):
    pass


async def run_tailor(
    *,
    app_folder: Path,
    data_dir: Path,
    parsed: dict,
    tailor_model: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    max_experience_pool: int,
    max_projects_pool: int,
    auto_commit: bool,
    style_guide_text: str,
    initial_user_feedback: str | None = None,
) -> bool:
    """Run the Tailor stage. Returns True if continued, False on abort."""
    master = data_dir / "master_resume"
    chunks = _load_chunks(master / "index.yaml")
    candidates = select_candidates(
        chunks=chunks,
        jd_skill_tags=parsed.get("skill_tags", []),
        max_experience=max_experience_pool,
        max_projects=max_projects_pool,
    )
    candidate_payload = _load_candidate_files(master, candidates)
    singletons = _load_singletons(master)

    tailor_dir = app_folder / "tailor"
    tailor_dir.mkdir(parents=True, exist_ok=True)
    resume_path = tailor_dir / "resume.md"
    selection_path = tailor_dir / "selection.json"

    user_feedback = initial_user_feedback
    need_compose = True
    selection: dict = {}
    while True:
        if need_compose:
            prior = resume_path.read_text(encoding="utf-8") if resume_path.exists() else None
            markdown, selection = await _compose_with_retry(
                tailor_model=tailor_model,
                parsed=parsed,
                singletons=singletons,
                candidate_payload=candidate_payload,
                style_guide_text=style_guide_text,
                target_words=target_words,
                max_bullets_total=max_bullets_total,
                max_projects=max_projects,
                prior_draft=prior,
                user_feedback=user_feedback,
            )
            resume_path.write_text(markdown, encoding="utf-8")
            selection_path.write_text(json.dumps(selection, indent=2), encoding="utf-8")
            user_feedback = None
            need_compose = False

        print_panel(
            "Tailor",
            f"Word count: {selection.get('word_count', '?')}\n"
            f"Bullets: {selection.get('bullet_count', '?')} (max {max_bullets_total})\n"
            f"Projects: {selection.get('project_count', '?')} (max {max_projects})\n"
            f"Selected: {', '.join(s['path'] for s in selection.get('selected', []))}\n"
            f"Dropped bullets: {len(selection.get('dropped_bullets', []))}",
        )

        action = write_and_wait_checkpoint(
            f"Review {resume_path}",
            allow_view=True,
            allow_retailor=True,
        )
        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Tailor checkpoint.")
            return False
        if action == CheckpointAction.VIEW:
            print(json.dumps(selection, indent=2))
            continue
        if action == CheckpointAction.EDIT:
            edit_and_revalidate(resume_path, validate=lambda t: parse_resume(t))
            # Whether valid or not, return to the prompt so the user can re-edit
            # or choose a different action. We do NOT re-run Tailor here — user edits win.
            continue
        if action == CheckpointAction.RETAILOR:
            feedback = ask("Feedback for re-tailor (free text)", default="").strip()
            if not feedback:
                print_warn("No feedback given; skipping re-tailor.")
                continue
            user_feedback = feedback
            need_compose = True
            continue

    if auto_commit:
        stage_all(data_dir)
        commit_in(data_dir, f"Apply {parsed['company']}/{parsed['role']}: tailor output")
    return True


async def _compose_with_retry(
    *,
    tailor_model: str,
    parsed: dict,
    singletons: dict,
    candidate_payload: list[dict],
    style_guide_text: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    prior_draft: str | None,
    user_feedback: str | None,
) -> tuple[str, dict]:
    """Call Tailor LLM. On strict-format validation failure, retry once with the error appended."""
    system = load_tailor_system_prompt()
    base_user = _build_user_prompt(
        parsed=parsed,
        singletons=singletons,
        candidates=candidate_payload,
        style_guide_text=style_guide_text,
        target_words=target_words,
        max_bullets_total=max_bullets_total,
        max_projects=max_projects,
        prior_draft=prior_draft,
        user_feedback=user_feedback,
    )
    for attempt in range(2):
        full = await _run_llm(system=system, user=base_user, model=tailor_model)
        markdown, selection = _split_artifacts(full)
        try:
            parse_resume(markdown)
            return markdown, selection
        except DesignerFormatError as e:
            if attempt == 1:
                # Out of retries — return what we got; checkpoint will surface the error via [e].
                print_warn(f"Tailor output failed strict-format validation: {e}")
                return markdown, selection
            base_user = base_user + (
                f"\n\n## VALIDATION ERROR (your prior response failed Designer's strict parser)\n"
                f"{e}\n\nFix the format and re-emit BOTH artifacts."
            )
    raise TailorError("unreachable")  # pragma: no cover


async def _run_llm(*, system: str, user: str, model: str) -> str:
    indicator = make_status("[cyan]composing tailored resume with Tailor…[/cyan]")
    indicator.start()
    last = ""
    try:
        async for message in query(
            prompt=user,
            options=ClaudeAgentOptions(model=model, system_prompt=system),
        ):
            text = _extract_text(message)
            if text:
                last = text
    finally:
        indicator.stop()
    return last.strip()


def _split_artifacts(full: str) -> tuple[str, dict]:
    if SELECTION_MARKER not in full:
        raise TailorError(
            f"Tailor output missing {SELECTION_MARKER} marker. Got:\n{full[:400]}"
        )
    md, sel_raw = full.split(SELECTION_MARKER, 1)
    md = md.strip()
    sel_raw = sel_raw.strip()
    if sel_raw.startswith("```"):
        sel_raw = sel_raw.strip("`").lstrip("json").strip()
    obj_start = sel_raw.find("{")
    if obj_start == -1:
        raise TailorError(f"selection.json portion has no JSON object: {sel_raw[:200]}")
    decoder = json.JSONDecoder()
    try:
        selection, _end = decoder.raw_decode(sel_raw[obj_start:])
    except json.JSONDecodeError as e:
        raise TailorError(f"selection.json portion is not valid JSON: {e}") from e
    return md, selection


def _build_user_prompt(
    *,
    parsed: dict,
    singletons: dict,
    candidates: list[dict],
    style_guide_text: str,
    target_words: int,
    max_bullets_total: int,
    max_projects: int,
    prior_draft: str | None,
    user_feedback: str | None,
) -> str:
    parts = [
        "## parsed_jd",
        json.dumps(parsed, indent=2),
        "",
        "## style_guide",
        style_guide_text,
        "",
        "## singletons",
        f"### contact.md\n{singletons['contact']}",
        f"### summary.md\n{singletons['summary']}",
        f"### education.md\n{singletons['education']}",
        f"### skills.yaml\n{singletons['skills_yaml']}",
        "",
        "## candidates",
    ]
    for c in candidates:
        parts.append(
            f"### {c['path']}  (type={c['type']}, score={c['score']}, current={c['current']})"
        )
        parts.append(c["body"])
        parts.append("")
    parts += [
        "## budget",
        json.dumps({
            "target_words": target_words,
            "max_bullets_total": max_bullets_total,
            "max_projects": max_projects,
        }, indent=2),
    ]
    if prior_draft is not None:
        parts += ["", "## prior_draft (your previous response)", prior_draft]
    if user_feedback:
        parts += ["", "## user_feedback (apply this)", user_feedback]
    return "\n".join(parts)


def _load_chunks(index_yaml: Path) -> list[ChunkRef]:
    raw = yaml.safe_load(index_yaml.read_text(encoding="utf-8")) or {}
    out: list[ChunkRef] = []
    for entry in raw.get("chunks", []):
        out.append(ChunkRef(
            path=entry["path"],
            type=entry.get("type", "experience"),
            skill_tags=list(entry.get("skill_tags", []) or []),
            current=bool(entry.get("current", False)),
        ))
    return out


def _load_candidate_files(master: Path, refs: list[ChunkRef]) -> list[dict]:
    out: list[dict] = []
    for r in refs:
        body = (master / r.path).read_text(encoding="utf-8")
        out.append({
            "path": r.path,
            "type": r.type,
            "score": r.score,
            "current": r.current,
            "body": body,
        })
    return out


def _load_singletons(master: Path) -> dict:
    return {
        "contact": (master / "contact.md").read_text(encoding="utf-8"),
        "summary": (master / "summary.md").read_text(encoding="utf-8"),
        "education": (master / "education.md").read_text(encoding="utf-8"),
        "skills_yaml": (master / "skills.yaml").read_text(encoding="utf-8"),
    }


def _extract_text(message: object) -> str:
    content = getattr(message, "content", None)
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)
