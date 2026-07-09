"""Mini Coding Agent — unified CLI entrypoint with multiple modes.

Usage:
    .venv/bin/python main.py                  Interactive menu
    .venv/bin/python main.py --cli            Interactive CLI
    .venv/bin/python main.py --solo "task"    One-shot, run and exit
    .venv/bin/python main.py --web            Web server (auto-kills old port)
    .venv/bin/python main.py --web --port 9000  Custom port
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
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
    apply_patch, bash, edit_file, git_diff, git_status,
    list_dir, read_file, write_file,
)
from context import ContextManager
from llm import LLMClient
from memory import VectorMemory
from prompts import SYSTEM_PROMPT
from session import AgentSession
from tools import ToolRegistry

console = Console()

SKILLS: dict[str, tuple[str, str]] = {
    "list_dir":    ("📂 list_dir",     "查看项目文件结构，隐藏敏感目录"),
    "read_file":   ("📖 read_file",    "读取 UTF-8 文本，支持长度截断"),
    "write_file":  ("✏️ write_file",  "创建或覆盖文本文件，需确认"),
    "edit_file":   ("🔧 edit_file",    "字符串精确匹配替换，需确认"),
    "apply_patch": ("📐 apply_patch",  "应用 unified diff 补丁，需确认"),
    "bash":        ("🖥️ bash",        "pytest / py_compile 白名单"),
    "git_status":  ("📋 git_status",   "只读查看工作区变更"),
    "git_diff":    ("📊 git_diff",     "只读查看代码差异"),
}

HELP_TEXT = """  /help, /h           帮助       /skills, /tools      工具列表
  /history            对话历史   /trace              运行轨迹
  /report             任务报告   /changes            修改记录
  /rollback           回滚修改   /context            上下文预算
  /context-detail     裁剪详情   /memory             长期记忆
  /remember <内容>    保存记忆   /search-memory, /search  <关键词>  关键词搜索
  /semantic-memory, /semantic <问题>  语义搜索
  /forget <id>        删除记忆   /forget-all         清空记忆
  /clear              清空会话   /new                新建会话
  /exit, /quit        退出"""


# ============================================================
# Helpers
# ============================================================

def parse_command(text: str) -> str | None:
    s = text.strip(); n = s.casefold()
    if n in {"exit", "quit"}: return f"/{n}"
    if s.startswith("/"):
        c, sep, r = s.partition(" ")
        return f"{c.casefold()}{sep}{r}" if sep else c.casefold()
    return None


def split_command(command: str) -> tuple[str, str]:
    n, s, r = command.partition(" "); return n, r if s else ""


def _role_content(m: Any) -> tuple[str | None, Any]:
    if isinstance(m, dict): return m.get("role"), m.get("content")
    return "assistant", getattr(m, "content", None)


def build_agent(approval_callback: ApprovalCallback | None = None) -> Agent:
    r = ToolRegistry()
    for t in (list_dir, read_file, write_file, edit_file, apply_patch, bash, git_status, git_diff):
        r.register(t)
    return Agent(LLMClient(), r, SYSTEM_PROMPT, approval_callback=approval_callback)


def _kill_port(port: int) -> None:
    """Kill any process listening on the given port."""
    try:
        out = subprocess.check_output(["lsof", "-ti", f":{port}"], stderr=subprocess.DEVNULL).decode().strip()
        for pid in out.split():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except (OSError, ValueError):
                pass
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass


def _yes_no(prompt: str, cancel_msg: str) -> bool:
    while True:
        try:
            a = input(prompt).strip().casefold()
        except (EOFError, KeyboardInterrupt):
            console.print(f"\n[yellow]{cancel_msg}[/]"); return False
        if a in {"yes", "y"}: return True
        if a in {"no", "n"}: return False
        console.print("[dim]请输入 yes 或 no。[/]")


def format_history(messages: list[Any], max_chars: int = 80) -> str:
    lines: list[str] = []
    for m in messages:
        role, content = _role_content(m)
        if role not in {"user", "assistant"} or not content: continue
        s = " ".join(str(content).split())
        if len(s) > max_chars: s = s[:max_chars - 3] + "..."
        lbl = "用户" if role == "user" else "助手"
        lines.append(f"{len(lines)+1}. {lbl}: {s}")
    return "\n".join(lines) if lines else "暂无对话历史。"


def format_approval_plan(tool_name: str, args: dict[str, Any], max_chars: int = 800) -> str:
    s = json.dumps(args, ensure_ascii=False, indent=2)
    return s[:max_chars] + "\n…(truncated)" if len(s) > max_chars else s


def rollback_with_confirmation(session: AgentSession, confirm: Callable[[], bool] | None = None) -> str:
    if not session.change_tracker.has_changes: return session.rollback()
    console.print(Panel(session.describe_changes(), title="[bold]📋 Changes to rollback[/]", border_style="yellow"))
    if confirm is None: confirm = lambda: _yes_no("[bold yellow]Rollback?[/] (yes/no): ", "Cancelled.")
    return "已取消回滚，文件未发生变化。" if not confirm() else session.rollback()


def forget_all_with_confirmation(session: AgentSession, confirm: Callable[[], bool] | None = None) -> str:
    console.print(Panel(session.describe_memories(), title="[bold]🧠 All memories[/]", border_style="red"))
    if confirm is None: confirm = lambda: _yes_no("[bold red]Clear all?[/] (yes/no): ", "Cancelled.")
    return "已取消清空长期记忆。" if not confirm() else session.forget_all_memories()


# ============================================================
# Claude Code-style CLI
# ============================================================

def _claude_header():
    console.print(Text.from_markup(
        "[bold bright_green]● Mini Coding Agent[/] [dim]v1.10[/]  "
        "[dim]· LLM + Tools + Loop[/]\n"
        "[dim]/help 帮助  /skills 工具  /exit 退出  -- 输入任务开始[/]\n"
    ))


def _claude_user_prompt() -> str | None:
    try:
        u = console.input("[bold bright_green]▸[/] ").rstrip()
    except (EOFError, KeyboardInterrupt):
        console.print("\n[yellow]Bye.[/]")
        return None
    return u


def _claude_output(text: str):
    console.print(Markdown(text))
    console.print()


def run_cli() -> None:
    try:
        agent = build_agent(approval_callback=cli_approval_callback)
    except EnvironmentError as exc:
        console.print(f"[red]配置错误: {exc}[/]"); return

    ctx = ContextManager(max_tokens=8000)
    mem = VectorMemory()
    session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)

    _claude_header()

    while True:
        user = _claude_user_prompt()
        if user is None: return
        if not user: continue

        cmd = parse_command(user)
        if cmd:
            cname, arg = split_command(cmd)

            if cname in {"/help", "/h"}:
                console.print(Panel(HELP_TEXT, title="[bold]Help[/]", border_style="bright_blue"))
            elif cname in {"/skills", "/tools"}:
                t = Table(show_header=True, header_style="bold bright_cyan", box=box.SIMPLE)
                t.add_column("Skill", style="green", width=18)
                t.add_column("Description", style="bright_white")
                t.add_column("Approval", style="yellow", width=8)
                for n, (l, d) in SKILLS.items():
                    t.add_row(l, d, "✓" if n in {"write_file","edit_file","apply_patch"} else "–")
                console.print(t)
            elif cname == "/history":
                console.print(Panel(format_history(session.messages), title="[bold]History[/]", border_style="bright_blue"))
            elif cname == "/trace":
                console.print(Panel(session.describe_trace(), title="[bold]Trace[/]", border_style="bright_cyan"))
            elif cname == "/report":
                console.print(Markdown(session.generate_report()))
            elif cname == "/context":
                console.print(Panel(session.describe_context(), title="[bold]Context[/]", border_style="magenta"))
            elif cname == "/context-detail":
                console.print(Panel(session.describe_context_detail(), title="[bold]Compression[/]", border_style="magenta"))
            elif cname == "/changes":
                console.print(Panel(session.describe_changes(), title="[bold]Changes[/]", border_style="yellow"))
            elif cname == "/rollback":
                console.print(Panel(rollback_with_confirmation(session), title="[bold]Rollback[/]", border_style="yellow"))
            elif cname == "/memory":
                console.print(Panel(session.describe_memories(), title="[bold]Memory[/]", border_style="bright_cyan"))
            elif cname == "/remember":
                console.print(session.remember(arg))
            elif cname in {"/search", "/search-memory"}:
                console.print(Panel(session.search_memories(arg.strip()), title="[bold]Search[/]", border_style="bright_blue"))
            elif cname in {"/semantic", "/semantic-memory"}:
                console.print(Panel(session.semantic_search_memories(arg.strip()), title="[bold]Semantic[/]", border_style="magenta"))
            elif cname == "/forget":
                console.print(session.forget_memory(arg.strip()))
            elif cname == "/forget-all":
                console.print(Panel(forget_all_with_confirmation(session), title="[bold]Clear All[/]", border_style="red"))
            elif cname == "/clear":
                session.clear(); console.print("[green]✓ Session cleared.[/]")
            elif cname == "/new":
                session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)
                console.print("[green]✓ New session.[/]")
            elif cname in {"/exit", "/quit"}:
                console.print("[yellow]Bye.[/]"); return
            else:
                console.print(f"[dim]Unknown: {cname}. /help for commands.[/]")
            continue

        with console.status("[bold green]Thinking…[/]", spinner="dots"):
            try:
                answer = session.ask(user)
            except RuntimeError as exc:
                console.print(f"[red]Error: {exc}[/]"); continue
        console.print()
        _claude_output(answer)


def cli_approval_callback(tool_name: str, args: dict[str, Any]) -> bool:
    plan = format_approval_plan(tool_name, args)
    console.print(Text.from_markup(f"\n[yellow]⚠[/] [bold]{tool_name}[/]  [dim]{plan[:200]}[/]"))
    if tool_name in {"edit_file", "apply_patch"} and "patch" in args:
        console.print(Syntax(args.get("patch", ""), "diff", theme="monokai", line_numbers=False))
    elif tool_name == "write_file":
        lang = "python" if args.get("path", "").endswith(".py") else "text"
        console.print(Syntax(args.get("content", ""), lang, theme="monokai"))
    return _yes_no("[yellow]Allow?[/] (yes/no): ", "Cancelled.")


# ============================================================
# Solo mode
# ============================================================

def run_solo(task: str) -> int:
    console.print(Text.from_markup(f"[dim]Solo · {task[:80]}...[/]\n"))
    try:
        agent = build_agent(approval_callback=lambda _n, _a: True)
    except EnvironmentError as exc:
        console.print(f"[red]{exc}[/]"); return 1

    session = AgentSession(agent, context_manager=ContextManager(max_tokens=8000), long_term_memory=VectorMemory())

    with console.status("[bold green]Working…[/]", spinner="dots"):
        try:
            answer = session.ask(task)
        except RuntimeError as exc:
            console.print(f"[red]{exc}[/]"); return 1
    console.print()
    _claude_output(answer)

    if session.change_tracker.has_changes:
        console.print(Panel(session.describe_changes(), title="[bold]Files changed[/]", border_style="yellow"))
    return 0


# ============================================================
# Web mode
# ============================================================

def run_web(port: int = 8080, host: str = "0.0.0.0") -> None:
    try:
        import uvicorn
    except ImportError:
        console.print("[red]uvicorn not found.[/] [yellow]Use: .venv/bin/python main.py --web[/]"); raise SystemExit(1)

    _kill_port(port)

    from web.backend.app import create_app
    app = create_app()

    console.print(Text.from_markup(
        f"\n[bold bright_green]● Mini Coding Agent Web[/] [dim]v1.10[/]\n"
        f"[dim]Backend → http://{host}:{port}[/]\n"
        f"[dim]Frontend → npm run dev → http://localhost:5173[/]\n"
        f"[dim]Ctrl+C to stop[/]\n"
    ))

    try:
        uvicorn.run(app, host=host, port=port, log_level="info")
    except KeyboardInterrupt:
        console.print("\n[yellow]Server stopped.[/]")


# ============================================================
# Menu
# ============================================================

def show_mode_menu() -> str | None:
    console.print(Text.from_markup(
        "\n[bold bright_green]● Mini Coding Agent[/] [dim]v1.10\n[/]"
        "[dim]LLM + ToolRegistry + Agent Loop[/]\n"
    ))
    console.print("[bold]Choose a mode:[/]\n")
    console.print("  [bright_green]1.[/] [bold]CLI[/]   [dim]Interactive chat[/]")
    console.print("  [bright_green]2.[/] [bold]Solo[/]  [dim]One-shot task, then exit[/]")
    console.print("  [bright_green]3.[/] [bold]Web[/]   [dim]Start backend server[/]")
    console.print("  [yellow]q.[/] [bold]Quit\n[/]")

    while True:
        try:
            c = console.input("[bold]1/2/3/q[/] ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return None
        if c in {"1", "cli"}: return "cli"
        if c in {"2", "solo"}: return "solo"
        if c in {"3", "web"}: return "web"
        if c in {"q", "quit", "exit"}: return None
        console.print("[dim]1, 2, 3 or q.[/]")


# ============================================================
# Main
# ============================================================

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Mini Coding Agent", add_help=False)
    p.add_argument("--help", action="store_true")
    p.add_argument("--cli", action="store_true")
    p.add_argument("--solo", type=str, metavar="TASK")
    p.add_argument("--web", action="store_true")
    p.add_argument("--port", type=int, default=8080)
    args = p.parse_args(argv)

    if args.help:
        print("Usage:\n  .venv/bin/python main.py                  Menu\n"
              "  .venv/bin/python main.py --cli            Chat\n"
              "  .venv/bin/python main.py --solo \"task\"    One-shot\n"
              "  .venv/bin/python main.py --web             Server"); return 0

    if args.solo is not None:
        return run_solo(args.solo)

    if args.web:
        run_web(port=args.port); return 0

    if args.cli:
        run_cli(); return 0

    choice = show_mode_menu()
    if choice is None: console.print("[yellow]Bye.[/]"); return 0
    if choice == "cli": run_cli()
    elif choice == "solo":
        try:
            t = console.input("[bold]Task:[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if t: run_solo(t)
    elif choice == "web": run_web()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
