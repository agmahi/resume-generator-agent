from __future__ import annotations

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

_console = Console()
_session: PromptSession | None = None


def print_panel(title: str, body: str) -> None:
    _console.print(Panel(body, title=title, title_align="left"))


def print_info(msg: str) -> None:
    _console.print(f"[dim]›[/dim] {msg}")


def print_warn(msg: str) -> None:
    _console.print(f"[yellow]⚠[/yellow] {msg}")


def print_error(msg: str) -> None:
    _console.print(f"[red]✗[/red] {msg}")


def confirm(prompt: str, default: bool = True) -> bool:
    return Confirm.ask(prompt, default=default)


def make_status(message: str):
    """Return a rich Status (spinner) attached to the shared console.

    Caller is responsible for `start()` / `stop()` (or use as a context manager).
    """
    return _console.status(message, spinner="dots")


def ask(prompt: str, default: str | None = None) -> str:
    return Prompt.ask(prompt, default=default or "")


async def read_user_input(label: str = "you") -> str:
    """Read a user message with proper paste support.

    Uses prompt_toolkit's async API so a multi-line clipboard paste arrives as
    one input event (newlines preserved within the string), instead of
    `input()`'s one-line-at-a-time behavior which would split a paste across
    multiple prompts. The async variant is required because the caller already
    runs inside an asyncio event loop — the sync `.prompt()` would try to
    start its own loop and raise RuntimeError. Submit with Enter, exit with
    Ctrl-D / Ctrl-C (raises EOFError / KeyboardInterrupt).
    """
    global _session
    if _session is None:
        _session = PromptSession()
    return await _session.prompt_async(HTML(f"\n<ansicyan><b>{label}</b></ansicyan> > "))
