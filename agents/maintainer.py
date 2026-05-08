from __future__ import annotations

import argparse
import asyncio
import sys

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, query

from .shared.bootstrap import ensure_master_resume_skeleton
from .shared.config import load_settings
from .shared.git_helpers import (
    commit_in,
    has_staged_changes,
    init_if_missing,
    stage_all,
    staged_diff_summary,
)
from .shared.prompts import load_maintainer_system_prompt
from .shared.sdk_client import make_maintainer_client
from .shared.terminal import (
    confirm,
    make_status,
    print_error,
    print_info,
    print_panel,
    print_warn,
    read_user_input,
)

EXIT_COMMANDS = {"/exit", "/quit", "/q"}


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="maintain",
        description="Interactive session to update your master resume.",
    )
    parser.add_argument("--data-dir", help="Override the resume data directory.")
    return parser.parse_args(argv)


async def _generate_commit_message(model: str, diff_summary: str) -> str:
    """Ask the model for a single-line conventional-style commit message."""
    prompt = (
        "Summarize the following resume changes in one short, specific commit "
        "message line. Format: 'Maintainer: <imperative phrase>'. "
        "Examples: 'Maintainer: add project vector-search', "
        "'Maintainer: update Acme bullet on cost savings', 'Maintainer: skills update'.\n\n"
        f"Changes (git diff --name-status):\n{diff_summary}\n\n"
        "Reply with the message line only, no quotes, no explanation."
    )
    last_text = ""
    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(model=model),
    ):
        text = _extract_text(message)
        if text:
            last_text = text
    return last_text.strip().splitlines()[0] if last_text else "Maintainer: session updates"


def _extract_text(message: object) -> str:
    """Best-effort extraction of text content from an SDK streamed message.

    The SDK yields message objects whose `.content` is a list of blocks; text
    blocks have a `.text` attribute. We tolerate variations across SDK versions.
    """
    content = getattr(message, "content", None)
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


def _describe_tool_use(message: object) -> str | None:
    """Return a short label for the first tool use in a message, or None.

    ToolUseBlocks have `.name` (str) and `.input` (dict). TextBlocks don't
    have `.name`, so this is a safe discriminator across SDK shape variations.
    """
    content = getattr(message, "content", None)
    if not content:
        return None
    for block in content:
        name = getattr(block, "name", None)
        if not isinstance(name, str):
            continue
        input_data = getattr(block, "input", None)
        if isinstance(input_data, dict):
            hint = (
                input_data.get("file_path")
                or input_data.get("path")
                or input_data.get("pattern")
            )
            if hint:
                return f"{name}: {hint}"
        return name
    return None


async def _stream_response(client: ClaudeSDKClient) -> None:
    """Stream the assistant's response with a 'thinking' spinner before first output.

    The spinner updates to show tool calls in flight (e.g., 'Read: projects/foo.md')
    while we wait for text. Once the first text arrives, the spinner stops and
    text streams to stdout. The spinner is always stopped on exit.
    """
    indicator = make_status("[cyan]thinking…[/cyan]")
    indicator.start()
    started_output = False
    try:
        async for message in client.receive_response():
            if not started_output:
                tool_use = _describe_tool_use(message)
                if tool_use:
                    indicator.update(f"[cyan]{tool_use}[/cyan]")
            text = _extract_text(message)
            if text:
                if not started_output:
                    indicator.stop()
                    started_output = True
                print(text, end="", flush=True)
    finally:
        if not started_output:
            indicator.stop()
    print()  # newline after streaming completes


async def _run_interactive_session(client: ClaudeSDKClient) -> None:
    print_info("Type your update (e.g., 'add a new project'). /exit to finish.")
    while True:
        try:
            user_input = await read_user_input("you")
        except (EOFError, KeyboardInterrupt):
            print_info("\nEnding session.")
            return
        cleaned = user_input.strip()
        if not cleaned:
            continue
        if cleaned.lower() in EXIT_COMMANDS:
            return

        await client.query(cleaned)
        await _stream_response(client)


async def _run(cli_data_dir: str | None) -> int:
    settings = load_settings(cli_data_dir=cli_data_dir)
    data_dir = settings.data_dir

    print_panel("Maintainer", f"Data directory: {data_dir}")

    if not data_dir.exists():
        if not confirm(f"Directory {data_dir} doesn't exist. Create it?", default=True):
            print_error("Aborted.")
            return 1

    if init_if_missing(data_dir):
        print_info(f"Initialized git repo at {data_dir}")
    if ensure_master_resume_skeleton(data_dir):
        print_info("Created empty master_resume/ skeleton.")

    master_resume_dir = data_dir / "master_resume"
    system_prompt = load_maintainer_system_prompt()

    async with make_maintainer_client(
        model=settings.model,
        system_prompt=system_prompt,
        cwd=master_resume_dir,
    ) as client:
        await _run_interactive_session(client)

    if not settings.git_auto_commit:
        print_info("Auto-commit disabled in settings; skipping commit.")
        return 0

    stage_all(data_dir)
    if not has_staged_changes(data_dir):
        print_info("No changes to commit.")
        return 0

    diff_summary = staged_diff_summary(data_dir)
    try:
        message = await _generate_commit_message(settings.model, diff_summary)
    except Exception as e:  # network / API failure shouldn't lose user work
        print_warn(f"Couldn't generate commit message ({e}); using a generic one.")
        message = "Maintainer: session updates"

    if commit_in(data_dir, message):
        print_info(f"Committed: {message}")
    return 0


def main() -> None:
    args = _parse_args(sys.argv[1:])
    sys.exit(asyncio.run(_run(cli_data_dir=args.data_dir)))


if __name__ == "__main__":
    main()
