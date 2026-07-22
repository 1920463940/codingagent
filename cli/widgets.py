"""Reusable lightweight widgets for CLI rendering."""

import time
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from cli.theme import (
    SUCCESS,
    WARNING,
    ERROR,
    TOOL,
    MUTED,
    DIM,
    BORDER,
    ACCENT,
    SEPARATOR,
    SEPARATOR_DOUBLE,
    TOOL_LABELS,
    TOOL_DESCRIPTIONS,
)

console = Console()


# ----------- separators -----------


def rule(text: str = "", style: str = BORDER) -> Rule:
    return Rule(text, style=style)


def sep(style: str = BORDER) -> None:
    console.print(rule(style=style))


def double_sep(style: str = BORDER) -> None:
    console.print(Rule(style=style))


# ----------- code blocks -----------


def code_block(content: str, language: str = "text") -> None:
    """Display a syntax-highlighted code block."""
    if not content.strip():
        console.print(Panel("(empty)", title="stdout", border_style=MUTED))
        return
    console.print(
        Syntax(content, language, theme="monokai", line_numbers=False, background_color="default")
    )


# ----------- status labels -----------


def status_icon(success: bool) -> Text:
    """Return a coloured status indicator."""
    if success:
        return Text("PASS", style=f"bold {SUCCESS}")
    return Text("FAIL", style=f"bold {ERROR}")


def time_label(elapsed_ms: float) -> Text:
    """Human-readable elapsed time."""
    if elapsed_ms < 1000:
        return Text(f"{elapsed_ms:.0f} ms", style=DIM)
    return Text(f"{elapsed_ms / 1000:.1f} s", style=DIM)


# ----------- tool list table -----------


def tools_table() -> Table:
    """Render the available tools as a compact table."""
    t = Table(show_header=True, header_style=f"bold {TOOL}", box=None, padding=(0, 1))
    t.add_column("Tool", style=TOOL, width=16)
    t.add_column("Summary", style="white")
    t.add_column("Appr", style=WARNING, width=5, justify="center")
    for name in TOOL_LABELS:
        desc = TOOL_DESCRIPTIONS.get(name, "")
        needs = "Y" if name in {"write_file", "edit_file", "apply_patch"} else "."
        t.add_row(TOOL_LABELS[name], desc, needs)
    return t


# ----------- key-value grid -----------


def kv_table(rows: list[tuple[str, str]], title: str = "", border_style: str = MUTED) -> None:
    """Render a compact key-value table."""
    t = Table(
        title=title, show_header=False, box=None, padding=(0, 1), title_style=f"bold {border_style}"
    )
    t.add_column("", style=ACCENT, width=14, justify="right")
    t.add_column("", style="white")
    for k, v in rows:
        t.add_row(k, v)
    console.print(t)


# ----------- timing -----------


class Stopwatch:
    """Simple context-manager stopwatch for tool execution timing."""

    def __init__(self):
        self.start: float = 0.0
        self.elapsed: float = 0.0

    def __enter__(self):
        self.start = time.monotonic()
        return self

    def __exit__(self, *args: Any):
        self.elapsed = (time.monotonic() - self.start) * 1000

    @property
    def elapsed_ms(self) -> float:
        return self.elapsed

    @property
    def label(self) -> Text:
        return time_label(self.elapsed)
