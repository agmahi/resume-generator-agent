from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

_console = Console()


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


def ask(prompt: str, default: str | None = None) -> str:
    return Prompt.ask(prompt, default=default or "")
