from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml
from claude_agent_sdk import ClaudeAgentOptions, query

from .shared.checkpoints import (
    CheckpointAction,
    edit_and_revalidate,
    terminal_checkpoint_yneditabort,
)
from .shared.git_helpers import commit_in, stage_all
from .shared.jd_fetch import fetch_jd_text
from .shared.prompts import load_parser_system_prompt
from .shared.slug import build_app_folder, is_url, next_available_app_folder
from .shared.terminal import make_status, print_error, print_info, print_panel


_REQUIRED_KEYS = {
    "company", "role", "location", "seniority",
    "must_have", "nice_to_have", "responsibilities",
    "compensation", "skill_tags", "unmappable_tags", "raw_text",
}


class ParserError(RuntimeError):
    pass


async def run_parser(
    *,
    source: str,
    data_dir: Path,
    parser_model: str,
    company_override: str | None,
    role_override: str | None,
    auto_commit: bool,
) -> tuple[Path, dict] | None:
    """Run the Parser stage. Returns (app_folder, parsed) or None on abort."""
    raw_text = fetch_jd_text(source)
    canonical_skills = _load_canonical_skills(data_dir / "master_resume" / "skills.yaml")

    parsed = await _extract(
        raw_text=raw_text,
        canonical_skills=canonical_skills,
        parser_model=parser_model,
    )

    # Apply CLI overrides BEFORE we slug the folder name.
    if company_override:
        parsed["company"] = company_override
    if role_override:
        parsed["role"] = role_override
    parsed["source"] = {"type": "url" if is_url(source) else "file", "value": source}
    parsed["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not parsed.get("company") or not parsed.get("role"):
        from .shared.terminal import ask
        if not parsed.get("company"):
            parsed["company"] = ask("Company (couldn't extract)", default="").strip() or "unknown"
        if not parsed.get("role"):
            parsed["role"] = ask("Role (couldn't extract)", default="").strip() or "unknown"

    today = datetime.now().strftime("%Y%m%d")
    base_folder = build_app_folder(
        data_dir=data_dir, company=parsed["company"], role=parsed["role"], date_yyyymmdd=today,
    )
    app_folder = next_available_app_folder(base_folder)
    parser_dir = app_folder / "parser"
    parser_dir.mkdir(parents=True)
    (parser_dir / "job_description.md").write_text(raw_text, encoding="utf-8")
    parsed_path = parser_dir / "parsed.json"
    parsed_path.write_text(json.dumps(parsed, indent=2), encoding="utf-8")

    print_panel(
        "Parser",
        f"Company: {parsed['company']}\n"
        f"Role: {parsed['role']}\n"
        f"Location: {parsed.get('location', '')}\n"
        f"Seniority: {parsed.get('seniority', 'unknown')}\n"
        f"Skill tags matched: {len(parsed.get('skill_tags', []))}\n"
        f"Unmappable warnings: {parsed.get('unmappable_tags', []) or '(none)'}\n"
        f"App folder: {app_folder}",
    )

    while True:
        action = terminal_checkpoint_yneditabort("Looks right?")
        if action == CheckpointAction.CONTINUE:
            break
        if action == CheckpointAction.ABORT:
            print_info("Aborted at Parser checkpoint.")
            return None
        if action == CheckpointAction.EDIT:
            ok = edit_and_revalidate(
                parsed_path,
                validate=lambda txt: _validate_parsed_json(json.loads(txt)),
            )
            if ok:
                parsed = json.loads(parsed_path.read_text(encoding="utf-8"))
                continue
            # If invalid, loop and re-prompt.

    if auto_commit:
        stage_all(data_dir)
        commit_in(data_dir, f"Apply {parsed['company']}/{parsed['role']}: parser output")

    return app_folder, parsed


async def _extract(
    *,
    raw_text: str,
    canonical_skills: list[str],
    parser_model: str,
) -> dict:
    system = load_parser_system_prompt()
    user = (
        f"canonical_skills:\n{json.dumps(canonical_skills)}\n\n"
        f"raw_jd_text:\n{raw_text}"
    )
    indicator = make_status("[cyan]extracting JD with Parser…[/cyan]")
    indicator.start()
    last = ""
    try:
        async for message in query(
            prompt=user,
            options=ClaudeAgentOptions(model=parser_model, system_prompt=system),
        ):
            text = _extract_text(message)
            if text:
                last = text
    finally:
        indicator.stop()
    last = last.strip()
    # Strip code fences if the model returned them despite the instruction.
    if last.startswith("```"):
        last = last.strip("`").lstrip("json").strip()
    # Find the start of the first JSON object and parse from there.
    # Models sometimes append commentary after the JSON despite the prompt.
    obj_start = last.find("{")
    if obj_start == -1:
        raise ParserError(f"Parser model returned no JSON object:\n{last}")
    decoder = json.JSONDecoder()
    try:
        parsed, _end = decoder.raw_decode(last[obj_start:])
    except json.JSONDecodeError as e:
        raise ParserError(f"Parser model returned non-JSON output:\n{last}\n\n({e})")
    _validate_parsed_json(parsed)
    return parsed


def _validate_parsed_json(parsed: dict) -> None:
    missing = _REQUIRED_KEYS - set(parsed.keys())
    if missing:
        raise ParserError(f"parsed.json missing required keys: {sorted(missing)}")
    if not isinstance(parsed.get("skill_tags"), list):
        raise ParserError("skill_tags must be a list")
    if not isinstance(parsed.get("unmappable_tags"), list):
        raise ParserError("unmappable_tags must be a list")


def _load_canonical_skills(skills_yaml: Path) -> list[str]:
    raw = yaml.safe_load(skills_yaml.read_text(encoding="utf-8")) or {}
    skills = raw.get("skills", [])
    flat: list[str] = []
    for entry in skills:
        if isinstance(entry, str):
            flat.append(entry)
        elif isinstance(entry, dict):
            # Three accepted shapes:
            #   {id: foo, ...}                   → 'foo' (current Maintainer output)
            #   {category: ..., items: [...]}    → flatten items
            #   {category: ..., skills: [...]}   → flatten skills
            if isinstance(entry.get("id"), str):
                flat.append(entry["id"])
            else:
                items = entry.get("items") or entry.get("skills") or []
                flat.extend([s for s in items if isinstance(s, str)])
    return flat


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
