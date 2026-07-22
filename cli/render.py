"""Rendering dispatch — bridges Agent events to CLI panels."""

import sys
import time
from typing import Any

from rich.console import Console

from cli.theme import (
    SUCCESS,
    WARNING,
    SEPARATOR,
    TOOL_LABELS,
)
from cli.widgets import sep, rule, tools_table, kv_table
from cli.panels import (
    banner_panel,
    tool_call_panel,
    tool_call_bash,
    approval_panel,
    summary_panel,
    status_bar,
    user_message,
    final_answer,
    error_panel,
    context_panel,
    memory_panel,
)

console = Console()


# ----------- single-key input -----------


def getch() -> str:
    """Read a single character from stdin without waiting for Enter.
    Returns first char of input() as fallback when terminal raw mode fails.
    """
    try:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            return sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:
        # Fallback for non-interactive environments (tests, CI, pipes)
        s = input("")
        return s[0].lower() if s else "n"


def prompt_yes_no() -> bool:
    """Ask for single-key y/n approval."""
    while True:
        key = getch().lower()
        if key in ("y", "\r", "\n"):
            console.print("y", style=f"bold {SUCCESS}")
            return True
        if key in ("n", "\x1b"):
            console.print("n", style=f"bold {WARNING}")
            return False
        if key == "\x03":
            raise KeyboardInterrupt
        console.print("请输入 yes 或 no。", style="dim")


# ----------- startup -----------


def render_banner(
    model: str = "", workspace: str = "", memory: bool = True, approval: bool = True
) -> None:
    banner_panel(model=model, workspace=workspace, memory=memory, approval=approval)


def render_tools() -> None:
    console.print(tools_table())


def render_help() -> None:
    console.print(rule("Commands"))
    console.print("  /help          Show this help", style="dim")
    console.print("  /tools         List available tools", style="dim")
    console.print("  /history       Show conversation history", style="dim")
    console.print("  /trace         Show last task trace", style="dim")
    console.print("  /report        Generate Markdown report", style="dim")
    console.print("  /context       Show token budget", style="dim")
    console.print("  /context-detail Show compression detail", style="dim")
    console.print("  /changes       Show modified files", style="dim")
    console.print("  /rollback      Rollback last change", style="dim")
    console.print("  /memory        List long-term memories", style="dim")
    console.print("  /remember <t>  Save a memory", style="dim")
    console.print("  /search  <kw>  Keyword search memory", style="dim")
    console.print("  /semantic <q>  Semantic search memory", style="dim")
    console.print("  /forget  <id>  Delete a memory", style="dim")
    console.print("  /forget-all    Clear all memories", style="dim")
    console.print("  /clear         Clear session", style="dim")
    console.print("  /new           New session", style="dim")
    console.print("  /exit          Quit", style="dim")


# ----------- agent turn -----------


def render_user_input(text: str) -> None:
    user_message(text)


def render_thinking() -> None:
    console.print(rule("Planning", style="dim"))
    console.print("  Analysing task, selecting tools...\n", style="dim")


def render_tool_call(
    tool_name: str,
    args: dict[str, Any],
    success: bool,
    elapsed_ms: float,
    result: str = "",
) -> None:
    if tool_name == "bash":
        exit_code = 0 if success else 1
        stdout = stderr = ""
        if result and "exit_code:" in result:
            parts = result.split("\n", 2)
            for p in parts:
                if p.startswith("stdout:"):
                    stdout = p[len("stdout:") :].strip()
                elif p.startswith("stderr:"):
                    stderr = p[len("stderr:") :].strip()
            try:
                exit_code = int(parts[0].replace("exit_code:", "").strip())
            except (ValueError, IndexError):
                pass
        tool_call_bash(
            tool_name, args, success, elapsed_ms, stdout=stdout, stderr=stderr, exit_code=exit_code
        )
    else:
        tool_call_panel(tool_name, args, success, elapsed_ms, output=result)


def render_approval(tool_name: str, args: dict[str, Any]) -> bool:
    approval_panel(tool_name, args)
    console.print("  ", end="")
    return prompt_yes_no()


def render_final_answer(text: str) -> None:
    final_answer(text)


def render_summary(
    answer: str, changed_files: list[str] = [], test_result: str = "", git_status: str = ""
) -> None:
    summary_panel(
        answer, changed_files=changed_files, test_result=test_result, git_status=git_status
    )


def render_status(
    iteration: int,
    max_iter: int,
    total_tools: int,
    messages_count: int,
    context_pct: int = 0,
    model: str = "",
) -> None:
    status_bar(
        iteration, max_iter, total_tools, messages_count, context_pct=context_pct, model=model
    )


def render_error(title: str, detail: str) -> None:
    error_panel(title, detail)


def render_context(token_count: int, max_tokens: int, message_count: int) -> None:
    context_panel(token_count, max_tokens, message_count)


def render_memory(items: list[str]) -> None:
    memory_panel(items)


def render_trace(text: str) -> None:
    from rich.panel import Panel

    console.print(Panel(text, title="Trace", border_style="dim"))


def render_report(text: str) -> None:
    from rich.markdown import Markdown

    console.print(Markdown(text))


def render_changes(text: str) -> None:
    from rich.panel import Panel

    console.print(Panel(text, title="Changes", border_style=WARNING))
