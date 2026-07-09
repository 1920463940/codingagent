"""Mini Coding Agent — unified CLI entrypoint with multiple modes.

Usage:
    python main.py                     Interactive CLI (default)
    python main.py --cli               Force interactive CLI
    python main.py --solo "task desc"  One-shot task, run and exit
    python main.py --web               Start Web UI backend server
    python main.py --web --port 9000   Web UI on custom port
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markdown import Markdown
from rich.text import Text
from rich.syntax import Syntax
from rich import box

from agent import Agent, ApprovalCallback
from coding_tools import (
    apply_patch,
    bash,
    edit_file,
    git_diff,
    git_status,
    list_dir,
    read_file,
    write_file,
)
from context import ContextManager
from llm import LLMClient
from memory import VectorMemory
from prompts import SYSTEM_PROMPT
from session import AgentSession
from tools import ToolRegistry

console = Console()

SKILLS: dict[str, tuple[str, str]] = {
    "list_dir":    ("📂 列出目录",   "查看项目文件结构，隐藏敏感目录"),
    "read_file":   ("📖 读取文件",   "读取 UTF-8 文本文件，支持长度截断"),
    "write_file":  ("✏️ 写入文件",  "创建或覆盖文本文件，需用户确认"),
    "edit_file":   ("🔧 精确替换",   "对文件中所有匹配字符串执行替换，需确认"),
    "apply_patch": ("📐 应用补丁",   "应用 unified diff 补丁，需确认"),
    "bash":        ("🖥️ 运行测试",  "白名单内执行 pytest 或 py_compile"),
    "git_status":  ("📋 Git 状态",   "只读查看工作区变更状态"),
    "git_diff":    ("📊 Git 差异",   "只读查看相对 HEAD 的代码差异"),
}

HELP_TEXT = """可用命令:
  /help, /h          显示帮助
  /history           显示对话摘要
  /trace             显示最近一次任务运行轨迹
  /report            生成 Markdown 报告
  /changes           显示最近修改文件
  /rollback          确认后回滚
  /context           显示上下文预算
  /context-detail    显示裁剪详情
  /skills, /tools    显示可用工具列表
  /memory            列出长期记忆
  /remember <内容>   保存长期记忆
  /search-memory, /search  <关键词> 关键词搜索
  /semantic-memory, /semantic <问题> 语义搜索
  /forget  <id>      删除记忆
  /forget-all        清空全部记忆
  /clear             清空当前会话
  /new               新建会话
  /exit, /quit       退出"""


# ============================================================
# Shared helpers
# ============================================================

def parse_command(text: str) -> str | None:
    stripped = text.strip()
    normalized = stripped.casefold()
    if normalized in {"exit", "quit"}:
        return f"/{normalized}"
    if stripped.startswith("/"):
        cmd, sep, rest = stripped.partition(" ")
        if sep:
            return f"{cmd.casefold()}{sep}{rest}"
        return cmd.casefold()
    return None


def split_command(command: str) -> tuple[str, str]:
    name, sep, rest = command.partition(" ")
    return name, rest if sep else ""


def _message_role_content(message: Any) -> tuple[str | None, Any]:
    if isinstance(message, dict):
        return message.get("role"), message.get("content")
    return "assistant", getattr(message, "content", None)


def build_agent(approval_callback: ApprovalCallback | None = None) -> Agent:
    registry = ToolRegistry()
    for tool in (list_dir, read_file, write_file, edit_file, apply_patch, bash, git_status, git_diff):
        registry.register(tool)
    return Agent(LLMClient(), registry, SYSTEM_PROMPT, approval_callback=approval_callback)


def show_banner():
    console.print(Panel(
        Text.from_markup(
            "[bold bright_green]Mini Coding Agent[/] [dim]V1.10[/]\n"
            "[dim italic]LLM + ToolRegistry + Agent Loop[/]",
            justify="center",
        ),
        box=box.HEAVY, border_style="bright_green", padding=(1, 2),
    ))


def show_skills():
    table = Table(
        title="🛠️ 可用工具 / Skills", title_style="bold bright_cyan",
        box=box.ROUNDED, border_style="bright_cyan",
        show_header=True, header_style="bold bright_cyan",
    )
    table.add_column("工具", style="bold green", width=16)
    table.add_column("功能", style="bright_white", width=24)
    table.add_column("说明", style="dim white")
    table.add_column("需要确认", style="bold yellow", width=10)
    for name, (label, desc) in SKILLS.items():
        requires = "是" if name in {"write_file", "edit_file", "apply_patch"} else "否"
        table.add_row(label, name, desc, requires)
    console.print(table)


def format_history(messages: list[Any], max_chars: int = 80) -> str:
    """Return plain-text conversation summary (used by tests and /history)."""
    lines: list[str] = []
    for message in messages:
        role, content = _message_role_content(message)
        if role not in {"user", "assistant"} or not content:
            continue
        summary = " ".join(str(content).split())
        if len(summary) > max_chars:
            summary = summary[:max(0, max_chars - 3)] + "..."
        label = "用户" if role == "user" else "助手"
        lines.append(f"{len(lines) + 1}. {label}: {summary}")
    return "\n".join(lines) if lines else "暂无对话历史。"


def format_history_rich(messages: list[Any], max_chars: int = 80) -> str:
    """Return rich-markup conversation summary for terminal display."""
    lines: list[str] = []
    for message in messages:
        role, content = _message_role_content(message)
        if role not in {"user", "assistant"} or not content:
            continue
        summary = " ".join(str(content).split())
        if len(summary) > max_chars:
            summary = summary[:max(0, max_chars - 3)] + "..."
        label = "🧑 用户" if role == "user" else "🤖 助手"
        lines.append(f"[yellow]{len(lines) + 1}.[/] {label}: {summary}")
    return "\n".join(lines) if lines else "[dim]暂无对话历史。[/]"


def format_approval_plan(tool_name: str, args: dict[str, Any], max_chars: int = 800) -> str:
    serialized = json.dumps(args, ensure_ascii=False, indent=2)
    if len(serialized) > max_chars:
        serialized = serialized[:max_chars] + "\n...（计划内容已截断）"
    return serialized


def _prompt_yes_no(prompt: str, cancel_message: str) -> bool:
    while True:
        try:
            answer = input(prompt).strip().casefold()
        except (EOFError, KeyboardInterrupt):
            console.print(f"\n[yellow]{cancel_message}[/]")
            return False
        if answer in {"yes", "y"}:
            return True
        if answer in {"no", "n"}:
            return False
        console.print("[dim]请输入 yes 或 no。[/]")


def rollback_with_confirmation(session: AgentSession, confirm: Callable[[], bool] | None = None) -> str:
    """Confirm and roll back the current session's most recent change set."""
    if not session.change_tracker.has_changes:
        return session.rollback()
    console.print(Panel(session.describe_changes(), title="[bold]📋 待回滚[/]", border_style="yellow"))
    if confirm is None:
        confirm = lambda: _prompt_yes_no("[bold yellow]确认回滚？[/] (yes/no): ", "未获得确认，已取消回滚。")
    if not confirm():
        return "已取消回滚，文件未发生变化。"
    return session.rollback()


def forget_all_with_confirmation(session: AgentSession, confirm: Callable[[], bool] | None = None) -> str:
    """Confirm before clearing all persistent long-term memories."""
    console.print(Panel(session.describe_memories(), title="[bold]🧠 全部记忆[/]", border_style="red"))
    if confirm is None:
        confirm = lambda: _prompt_yes_no("[bold red]确认清空？[/] (yes/no): ", "未获得确认，已取消清空。")
    if not confirm():
        return "已取消清空长期记忆。"
    return session.forget_all_memories()


# ============================================================
# CLI mode — interactive multi-turn conversation
# ============================================================

def cli_approval_callback(tool_name: str, args: dict[str, Any]) -> bool:
    plan_text = format_approval_plan(tool_name, args)
    if tool_name in {"edit_file", "apply_patch"} and "patch" in args:
        syntax = Syntax(args.get("patch", ""), "diff", theme="monokai", line_numbers=False)
        console.print(syntax)
    elif tool_name == "write_file":
        lang = "python" if args.get("path", "").endswith(".py") else "text"
        console.print(Syntax(args.get("content", ""), lang, theme="monokai"))
    console.print(Panel(Text(plan_text), title=f"[bold yellow]⚠️ {tool_name}[/]", border_style="yellow", box=box.ROUNDED))
    return _prompt_yes_no("[bold yellow]是否允许执行？[/] (yes/no): ", "未获得确认，已取消修改。")


def run_cli() -> None:
    try:
        agent = build_agent(approval_callback=cli_approval_callback)
    except EnvironmentError as exc:
        console.print(f"[red]配置错误: {exc}[/]")
        return

    ctx = ContextManager(max_tokens=8000)
    mem = VectorMemory()
    session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)

    show_banner()
    console.print("[dim]输入任务开始对话，输入 /help 查看命令，输入 /skills 查看可用工具。[/]\n")

    while True:
        try:
            user_input = console.input("[bold green]任务>[/] ")
        except (EOFError, KeyboardInterrupt):
            console.print("\n[yellow]再见。[/]")
            return

        if not user_input.strip():
            continue

        command = parse_command(user_input)
        if command:
            cmd_name, argument = split_command(command)
            if cmd_name in {"/help", "/h"}:
                console.print(Panel(HELP_TEXT, title="[bold]📖 帮助[/]", border_style="bright_blue", box=box.ROUNDED))
            elif cmd_name in {"/skills", "/tools"}:
                show_skills()
            elif cmd_name == "/history":
                console.print(Panel(Markdown(format_history_rich(session.messages)), title="[bold]💬 对话历史[/]", border_style="bright_blue", box=box.ROUNDED))
            elif cmd_name == "/trace":
                console.print(Panel(session.describe_trace(), title="[bold]📍 运行轨迹[/]", border_style="bright_cyan"))
            elif cmd_name == "/report":
                console.print(Markdown(session.generate_report()))
            elif cmd_name == "/context":
                console.print(Panel(session.describe_context(), title="[bold]📐 上下文[/]", border_style="bright_magenta"))
            elif cmd_name == "/context-detail":
                console.print(Panel(session.describe_context_detail(), title="[bold]📏 裁剪详情[/]", border_style="magenta"))
            elif cmd_name == "/changes":
                console.print(Panel(session.describe_changes(), title="[bold]📝 修改记录[/]", border_style="yellow"))
            elif cmd_name == "/rollback":
                console.print(Panel(rollback_with_confirmation(session), title="[bold]↩️ 回滚[/]", border_style="yellow"))
            elif cmd_name == "/memory":
                console.print(Panel(session.describe_memories(), title="[bold]🧠 长期记忆[/]", border_style="bright_cyan"))
            elif cmd_name == "/remember":
                console.print(Panel(session.remember(argument), title="[bold]💾 保存[/]", border_style="green"))
            elif cmd_name == "/search" or cmd_name == "/search-memory":
                console.print(Panel(session.search_memories(argument.strip()), title="[bold]🔍 关键词搜索[/]", border_style="bright_blue"))
            elif cmd_name == "/semantic" or cmd_name == "/semantic-memory":
                console.print(Panel(session.semantic_search_memories(argument.strip()), title="[bold]🔮 语义搜索[/]", border_style="bright_magenta"))
            elif cmd_name == "/forget":
                console.print(Panel(session.forget_memory(argument.strip()), title="[bold]🗑️ 删除[/]", border_style="red"))
            elif cmd_name == "/forget-all":
                console.print(Panel(forget_all_with_confirmation(session), title="[bold]🗑️ 清空全部[/]", border_style="red"))
            elif cmd_name == "/clear":
                session.clear()
                console.print("[green]✓[/] 当前会话已清空。")
            elif cmd_name == "/new":
                session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)
                console.print("[green]✓[/] 已创建新会话。")
            elif cmd_name in {"/exit", "/quit"}:
                console.print("[yellow]再见。[/]")
                return
            else:
                console.print(f"[dim]未知命令: {cmd_name}。输入 /help 查看可用命令。[/]")
            continue

        with console.status("[bold green]Agent 正在思考...[/]", spinner="dots"):
            try:
                answer = session.ask(user_input.strip())
            except RuntimeError as exc:
                console.print(f"[red]配置错误: {exc}[/]")
                continue
        console.print("")
        console.print(Panel(Markdown(answer), title="[bold green]🤖 Agent[/]", border_style="green", box=box.ROUNDED))


# ============================================================
# Solo mode — one-shot task, run and exit
# ============================================================

def run_solo(task: str) -> int:
    """Execute a single task and exit. Writes are auto-approved in solo mode."""
    console.print(Text.from_markup(f"[dim]Solo mode: executing task and exiting...[/]\n"))
    console.print(Panel(Text(task), title="[bold]🎯 Task[/]", border_style="bright_cyan", box=box.ROUNDED))

    try:
        agent = build_agent(approval_callback=lambda _name, _args: True)
    except EnvironmentError as exc:
        console.print(f"[red]配置错误: {exc}[/]")
        return 1

    ctx = ContextManager(max_tokens=8000)
    session = AgentSession(agent, context_manager=ctx, long_term_memory=VectorMemory())

    with console.status("[bold green]Agent 正在执行任务...[/]", spinner="dots"):
        try:
            answer = session.ask(task)
        except RuntimeError as exc:
            console.print(f"[red]配置错误: {exc}[/]")
            return 1

    console.print("")
    console.print(Panel(Markdown(answer), title="[bold green]🤖 Result[/]", border_style="green", box=box.ROUNDED))

    # Show changes summary
    if session.change_tracker.has_changes:
        console.print(Panel(session.describe_changes(), title="[bold]📝 Files Modified[/]", border_style="yellow"))

    console.print("\n[dim]Trace:[/]")
    console.print(Panel(session.describe_trace(), border_style="bright_cyan"))
    return 0


# ============================================================
# Web mode — start FastAPI backend
# ============================================================

def run_web(port: int = 8080, host: str = "0.0.0.0") -> None:
    """Start the FastAPI Web UI backend server."""
    try:
        import uvicorn
    except ImportError:
        console.print("[red]uvicorn 未安装。请执行 pip install uvicorn[/]")
        raise SystemExit(1)

    from web.backend.app import create_app
    app = create_app()

    console.print(Panel(
        Text.from_markup(
            f"[bold bright_green]Mini Coding Agent Web UI[/] [dim]V1.10[/]\n"
            f"[dim]Backend:  http://{host}:{port}[/]\n"
            f"[dim]Frontend: npm run dev → http://localhost:5173[/]",
            justify="center",
        ),
        box=box.HEAVY, border_style="bright_green",
    ))
    console.print("[dim]Press Ctrl+C to stop.[/]\n")
    uvicorn.run(app, host=host, port=port, log_level="info")


# ============================================================
# Menu mode — let the user choose (when no args given)
# ============================================================

def show_mode_menu() -> str | None:
    """Display an interactive menu to pick a run mode. Returns the chosen mode or None to exit."""
    show_banner()

    console.print(Text.from_markup("\n[bold]请选择运行模式:[/]\n"))

    options: list[tuple[str, str, str, str]] = [
        ("1", "CLI",       "多轮交互对话",                "python main.py --cli"),
        ("2", "Solo",      "一次性任务，执行完退出",        "python main.py --solo \"...\""),
        ("3", "Web",       "启动 Web UI 后端 + 前端浏览器", "python main.py --web"),
    ]

    for key, name, desc, alias in options:
        console.print(f"  [bold bright_green]{key}.[/] [bold]{name}[/]  [dim]— {desc}[/]")
        console.print(f"          [dim italic]{alias}[/]")

    console.print(f"\n  [bold yellow]q.[/] [bold]Quit[/]  [dim]— 退出[/]")
    console.print("")

    while True:
        try:
            choice = console.input("[bold]请输入选项 (1/2/3/q):[/] ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return None

        if choice in {"1", "cli"}:
            return "cli"
        if choice in {"2", "solo"}:
            return "solo"
        if choice in {"3", "web"}:
            return "web"
        if choice in {"q", "quit", "exit"}:
            return None
        console.print("[dim]请选择 1, 2, 3 或 q。[/]")


# ============================================================
# Main entrypoint
# ============================================================

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mini Coding Agent — multiple run modes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python main.py                        Interactive menu
  python main.py --cli                  Interactive CLI
  python main.py --solo "fix the bug"   One-shot run
  python main.py --web                  Start Web server
  python main.py --web --port 9000      Web on custom port""",
    )
    parser.add_argument("--cli", action="store_true", help="Launch interactive CLI mode")
    parser.add_argument("--solo", type=str, metavar="TASK", help="Run a single task and exit (auto-approves writes)")
    parser.add_argument("--web", action="store_true", help="Start the FastAPI Web UI backend")
    parser.add_argument("--port", type=int, default=8080, help="Port for --web mode (default: 8080)")
    args = parser.parse_args(argv)

    # Explicit mode via flags
    if args.solo is not None:
        return run_solo(args.solo)

    if args.web:
        run_web(port=args.port)
        return 0

    if args.cli:
        run_cli()
        return 0

    # No flags — show interactive menu
    choice = show_mode_menu()
    if choice is None:
        console.print("[yellow]Goodbye.[/]")
        return 0
    if choice == "cli":
        run_cli()
    elif choice == "solo":
        task = console.input("[bold]请输入一次性任务:[/] ").strip()
        if task:
            return run_solo(task)
    elif choice == "web":
        run_web()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
