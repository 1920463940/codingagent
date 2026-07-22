"""CLI panel renderers — banner, tool call, approval, summary, status bar."""

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich import box

from cli.theme import (
    SUCCESS,
    WARNING,
    ERROR,
    TOOL,
    HEADER,
    MUTED,
    DIM,
    BORDER,
    ACCENT,
    SEPARATOR,
    SEPARATOR_DOUBLE,
    TOOL_LABELS,
)
from cli.widgets import code_block, time_label

console = Console()

APPROVED_TOOLS = frozenset({"write_file", "edit_file", "apply_patch"})


# ----------- Banner -----------


def banner_panel(
    model: str = "", workspace: str = "", memory: bool = True, approval: bool = True
) -> None:
    """Render the startup banner."""
    from rich.columns import Columns

    rows: list[tuple[str, str]] = [
        ("Workspace", workspace or "/workspace"),
        ("Model", model[:40] if model else "configuring..."),
        ("Memory", "Enabled" if memory else "Disabled"),
        ("Approval", "Enabled" if approval else "Disabled"),
    ]
    t = Table(show_header=False, box=None, padding=(0, 1))
    t.add_column("k", style=ACCENT, width=12, justify="right")
    t.add_column("v", style="white")
    for k, v in rows:
        t.add_row(k, v)

    header = Text()
    header.append("CodingAgent CLI", style="bold bright_green")
    header.append("    v1.10", style=DIM)

    commands = Text(
        "  /help  /tools  /context  /memory  /changes  /trace  /rollback  /exit", style=DIM
    )

    inner = Table(show_header=False, box=None, padding=(0, 1))
    inner.add_column("", ratio=1)
    inner.add_row(header)
    inner.add_row("")
    inner.add_row(t)
    inner.add_row("")
    inner.add_row(Text("Commands", style=f"bold {HEADER}"))
    inner.add_row(commands)

    console.print("")
    console.print(Panel(inner, box=box.HEAVY, border_style=BORDER, padding=(1, 3)))


# ----------- Tool call panel -----------


def tool_call_panel(
    tool_name: str, args: dict[str, Any], success: bool, elapsed_ms: float, output: str = ""
) -> None:
    """Render a single tool invocation result."""
    label = TOOL_LABELS.get(tool_name, tool_name.upper())
    status_text = "PASS" if success else "FAIL"
    status_style = SUCCESS if success else ERROR

    inner = Text()
    inner.append(f"\nPath\n", style=f"bold {ACCENT}")
    inner.append(f"  {args.get('path', args.get('command', '—'))}\n", style="white")

    if tool_name == "bash" and "command" in args:
        inner.append(f"Command\n", style=f"bold {ACCENT}")
        inner.append(f"  {args['command']}\n", style=DIM)

    inner.append(f"Status\n", style=f"bold {ACCENT}")
    inner.append(f"  {status_text}\n", style=f"bold {status_style}")

    inner.append(f"Time\n", style=f"bold {ACCENT}")
    inner.append(f"  {time_label(elapsed_ms)}\n", style="white")

    if output:
        inner.append(f"Output\n", style=f"bold {ACCENT}")
        inner.append("  ", style="white")
        summary = " ".join(output.split())[:200]
        if len(output) > 200:
            summary += "... [truncated]"
        inner.append(summary, style=DIM)

    border = SUCCESS if success else ERROR
    console.print(
        Panel(
            inner,
            title=f"  {label}  ",
            title_align="left",
            border_style=border,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


def tool_call_bash(
    tool_name: str,
    args: dict[str, Any],
    success: bool,
    elapsed_ms: float,
    stdout: str = "",
    stderr: str = "",
    exit_code: int = 0,
) -> None:
    """Render a bash tool invocation with stdout/stderr."""
    label = TOOL_LABELS.get(tool_name, tool_name.upper())
    status_text = "PASS" if success else "FAIL"
    status_style = SUCCESS if success else ERROR
    border = SUCCESS if success else ERROR

    inner = Text()
    inner.append(f"\nCommand", style=f"bold {ACCENT}")
    inner.append(f"\n  {args.get('command', '—')}\n", style="white")
    inner.append(f"Exit", style=f"bold {ACCENT}")
    inner.append(f"  {exit_code}\n", style=status_style)
    inner.append(f"Time", style=f"bold {ACCENT}")
    inner.append(f"  {time_label(elapsed_ms)}\n", style="white")

    if stdout:
        lines = stdout.strip().splitlines()
        preview = "\n".join(lines[-15:]) if len(lines) > 15 else stdout.strip()
        inner.append(f"\nstdout", style=f"bold {ACCENT}")
        inner.append(f"\n{preview}\n", style=DIM)
    if stderr:
        inner.append(f"\nstderr", style=f"bold {WARNING}")
        inner.append(f"\n{stderr.strip()[:500]}\n", style=DIM)

    console.print(
        Panel(
            inner,
            title=f"  {label}  ",
            title_align="left",
            border_style=border,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Approval panel -----------


def approval_panel(tool_name: str, args: dict[str, Any]) -> None:
    """Render the approval request panel."""
    inner = Text()
    inner.append(f"\nTool\n", style=f"bold {ACCENT}")
    inner.append(f"  {tool_name}\n", style="white")

    if "path" in args:
        inner.append(f"Target\n", style=f"bold {ACCENT}")
        inner.append(f"  {args['path']}\n", style="white")
    if tool_name in {"edit_file"} and "old" in args:
        inner.append(f"Old\n", style=f"bold {ACCENT}")
        inner.append(f"  {args['old'][:120]}\n", style=DIM)
    if tool_name in {"write_file", "edit_file"}:
        content = args.get("content", "")
        if content and len(content) < 200:
            inner.append(f"Content\n", style=f"bold {ACCENT}")
            inner.append(f"  {content}\n", style=DIM)
        elif content:
            inner.append(f"Content\n", style=f"bold {ACCENT}")
            inner.append(f"  ({len(content)} chars)\n", style=DIM)
    if tool_name == "apply_patch":
        patch = args.get("patch", "")
        if patch and len(patch) < 200:
            inner.append(f"Patch\n", style=f"bold {ACCENT}")
            inner.append(f"  {patch}\n", style=DIM)
        elif patch:
            inner.append(f"Patch", style=f"bold {ACCENT}")
            inner.append(f"  ({len(patch)} chars)\n", style=DIM)

    inner.append(f"\n[y] Approve   [n] Deny\n", style=f"bold {WARNING}")

    console.print(
        Panel(
            inner,
            title="  Approval Required  ",
            title_align="left",
            border_style=WARNING,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Summary panel -----------


def summary_panel(
    answer: str,
    changed_files: list[str] = [],
    test_result: str = "",
    git_status: str = "",
) -> None:
    """Render the final summary after agent task completion."""
    inner = Text()
    if changed_files:
        inner.append("\nModified\n", style=f"bold {SUCCESS}")
        for f in changed_files:
            inner.append(f"  {f}\n", style="white")
    if test_result:
        inner.append(f"\nTest\n", style=f"bold {SUCCESS}")
        inner.append(f"  {test_result}\n", style="white")
    if git_status:
        inner.append(f"\nGit\n", style=f"bold {ACCENT}")
        inner.append(f"  {git_status}\n", style=DIM)
    inner.append(f"\n{answer}\n", style="white")

    console.print(
        Panel(
            inner,
            title="  Summary  ",
            title_align="left",
            border_style=SUCCESS,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Status bar -----------


def status_bar(
    iteration: int,
    max_iter: int,
    total_tools: int,
    messages_count: int,
    context_pct: int = 0,
    model: str = "",
) -> None:
    """Render a compact status bar after each turn."""
    items: list[tuple[str, str]] = []
    if model:
        items.append(("Model", model[:20]))
    items += [
        ("Iteration", f"{iteration}/{max_iter}"),
        ("Tools", str(total_tools)),
        ("Messages", str(messages_count)),
    ]
    if context_pct > 0:
        items.append(("Context", f"{context_pct}%"))

    bar = "  " + "  ·  ".join(f"[{ACCENT}]{k}[/] [white]{v}[/]" for k, v in items)
    console.print(Text.from_markup(bar))
    console.print(Rule(style=BORDER))


# ----------- User message -----------


def user_message(text: str) -> None:
    console.print(
        Panel(
            Text(text, style="white"),
            title="You",
            title_align="left",
            border_style=MUTED,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Final answer -----------


def final_answer(text: str) -> None:
    console.print(
        Panel(
            Text(text, style="white"),
            title="Final Answer",
            title_align="left",
            border_style=SUCCESS,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Error panel -----------


def error_panel(title: str, detail: str) -> None:
    console.print(
        Panel(
            Text(detail, style="white"),
            title=f"  {title}  ",
            title_align="left",
            border_style=ERROR,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Context stats -----------


def context_panel(token_count: int, max_tokens: int, message_count: int) -> None:
    pct = min(100, token_count * 100 // max(max_tokens, 1))
    inner = Text()
    inner.append(f"  Tokens:    {token_count} / {max_tokens}\n", style="white")
    inner.append(f"  Usage:     {pct}%\n", style=SUCCESS if pct < 85 else WARNING)
    inner.append(f"  Messages:  {message_count}\n", style=DIM)
    console.print(
        Panel(
            inner,
            title="Context",
            title_align="left",
            border_style=MUTED,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


# ----------- Memory panel -----------


def memory_panel(items: list[str]) -> None:
    if not items:
        console.print(Panel("(empty)", title="Memory", border_style=MUTED, box=box.ROUNDED))
        return
    inner = Text()
    for i, item in enumerate(items[-10:], 1):
        inner.append(f"  {i}. {item}\n", style="white")
    console.print(
        Panel(
            inner,
            title=f"Memory ({len(items)} items)",
            title_align="left",
            border_style=MUTED,
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )
