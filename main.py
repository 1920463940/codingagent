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
    console.print(Panel(session.describe_changes(), title="[bold]📋 待回滚[/]", border_style="yellow"))
    if confirm is None: confirm = lambda: _yes_no("[bold yellow]确认回滚以上文件？[/] (yes/no): ", "未获得确认，已取消回滚。")
    return "已取消回滚，文件未发生变化。" if not confirm() else session.rollback()


def forget_all_with_confirmation(session: AgentSession, confirm: Callable[[], bool] | None = None) -> str:
    console.print(Panel(session.describe_memories(), title="[bold]🧠 全部记忆[/]", border_style="red"))
    if confirm is None: confirm = lambda: _yes_no("[bold red]确认清空全部长期记忆？[/] (yes/no): ", "未获得确认，已取消清空。")
    return "已取消清空长期记忆。" if not confirm() else session.forget_all_memories()


# ============================================================
# Claude Code-style CLI
# ============================================================

def show_banner():
    console.print(Text.from_markup(
        "\n[bold bright_green]  Mini Coding Agent[/] [dim]v1.10[/]  "
        "[dim]· LLM + Tools + Loop[/]\n"
    ))


def show_banner_big():
    console.print(Panel(
        Text.from_markup(
            "[bold bright_green]Mini Coding Agent[/] [dim]V1.10[/]\n"
            "[dim italic]LLM + ToolRegistry + Agent Loop[/]",
            justify="center",
        ),
        box=box.HEAVY, border_style="bright_green", padding=(1, 2),
    ))


def _cli_header():
    show_banner()
    console.print(
        "[dim]  /help 帮助  /skills 工具  /history 历史  /exit 退出[/]\n"
        "[dim]  直接输入任务即可开始对话[/]\n"
    )


def _cli_user_prompt() -> str | None:
    try:
        return console.input("[bold bright_green]  ▸[/] ").rstrip()
    except (EOFError, KeyboardInterrupt):
        console.print("\n[yellow]  再见。[/]\n")
        return None


def _cli_output(title: str, text: str, color: str = "green"):
    console.print()
    console.print(f"  [bold {color}]{title}[/]")
    console.print(f"  [dim]{'─' * 60}[/]")
    console.print(Markdown(text))
    console.print()


def _cli_tool_result(tool_name: str, status: str, result: str):
    icon = {"ok": "[green]✓[/]", "canceled": "[yellow]✗[/]", "failed": "[red]✗[/]", "pytest_failed": "[red]✗[/]"}.get(status, "[dim]·[/]")
    summary = " ".join(result.split())[:100]
    console.print(f"  {icon} [dim]{tool_name}[/] [dim]{summary}[/]")


def run_cli() -> None:
    try:
        agent = build_agent(approval_callback=cli_approval_callback)
    except EnvironmentError as exc:
        console.print(f"[red]配置错误: {exc}[/]"); return

    ctx = ContextManager(max_tokens=8000)
    mem = VectorMemory()
    session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)

    _cli_header()

    while True:
        user = _cli_user_prompt()
        if user is None: return
        if not user: continue

        cmd = parse_command(user)
        if cmd:
            cname, arg = split_command(cmd)
            if cname in {"/help", "/h"}:
                console.print(Panel(HELP_TEXT, title="📖 帮助", border_style="bright_blue", box=box.ROUNDED))
            elif cname in {"/skills", "/tools"}:
                t = Table(show_header=True, header_style="bold bright_cyan", box=box.SIMPLE_HEAVY, padding=(0,1))
                t.add_column("工具", style="green", width=20)
                t.add_column("说明", style="bright_white")
                t.add_column("需确认", style="yellow", width=8, justify="center")
                for n, (l, d) in SKILLS.items():
                    t.add_row(l, d, "✦" if n in {"write_file","edit_file","apply_patch"} else "·")
                console.print(t)
            elif cname == "/history":
                console.print(Panel(format_history(session.messages), title="💬 对话历史", border_style="bright_blue", box=box.ROUNDED))
            elif cname == "/trace":
                console.print(Panel(session.describe_trace(), title="📍 运行轨迹", border_style="bright_cyan"))
            elif cname == "/report":
                console.print(Panel(Markdown(session.generate_report()), title="📄 任务报告", border_style="green", box=box.ROUNDED))
            elif cname == "/context":
                console.print(Panel(session.describe_context(), title="📐 上下文", border_style="bright_magenta"))
            elif cname == "/context-detail":
                console.print(Panel(session.describe_context_detail(), title="📏 裁剪详情", border_style="magenta"))
            elif cname == "/changes":
                console.print(Panel(session.describe_changes(), title="📝 修改记录", border_style="yellow"))
            elif cname == "/rollback":
                console.print(Panel(rollback_with_confirmation(session), title="↩️ 回滚", border_style="yellow"))
            elif cname == "/memory":
                console.print(Panel(session.describe_memories(), title="🧠 长期记忆", border_style="bright_cyan"))
            elif cname == "/remember":
                console.print(f"  [green]✓[/] {session.remember(arg)}")
            elif cname in {"/search", "/search-memory"}:
                console.print(Panel(session.search_memories(arg.strip()), title="🔍 搜索", border_style="bright_blue"))
            elif cname in {"/semantic", "/semantic-memory"}:
                console.print(Panel(session.semantic_search_memories(arg.strip()), title="🔮 语义搜索", border_style="bright_magenta"))
            elif cname == "/forget":
                console.print(f"  {session.forget_memory(arg.strip())}")
            elif cname == "/forget-all":
                console.print(Panel(forget_all_with_confirmation(session), title="🗑️ 清空", border_style="red"))
            elif cname == "/clear":
                session.clear(); console.print("  [green]✓ 已清空。[/]")
            elif cname == "/new":
                session = AgentSession(agent, context_manager=ctx, long_term_memory=mem)
                console.print("  [green]✓ 新建会话。[/]")
            elif cname in {"/exit", "/quit"}:
                console.print("  [yellow]再见。[/]\n"); return
            else:
                console.print(f"  [dim]未知命令: {cname}，/help 查看帮助[/]")
            continue

        console.print()
        with console.status("  [bold bright_green]● 思考中…[/]", spinner="dots"):
            try:
                answer = session.ask(user)
            except RuntimeError as exc:
                console.print(f"\n  [red]错误: {exc}[/]"); continue

        # Show tool outputs compactly
        trace = session.last_trace
        if trace:
            for ev in trace.events:
                if ev.kind == "tool_result":
                    _cli_tool_result(ev.tool_name or "?", ev.status, ev.result_summary)

        _cli_output("🤖 Agent", answer)


def cli_approval_callback(tool_name: str, args: dict[str, Any]) -> bool:
    plan = format_approval_plan(tool_name, args)
    console.print(f"\n  [bold yellow]⚠ 需要确认: {tool_name}[/]")
    console.print(f"  [dim]{plan[:300]}[/]")
    if tool_name in {"edit_file", "apply_patch"} and "patch" in args:
        console.print(Syntax(args.get("patch", ""), "diff", theme="monokai", line_numbers=False))
    elif tool_name == "write_file":
        lang = "python" if args.get("path", "").endswith(".py") else "text"
        console.print(Syntax(args.get("content", ""), lang, theme="monokai"))
    return _yes_no("  [bold yellow]是否允许？[/] (yes/no): ", "  未获得确认，已取消。")


# ============================================================
# Solo mode
# ============================================================

def run_solo(task: str) -> int:
    show_banner_big()
    console.print(Text.from_markup(f"  [dim]Solo · {task[:80]}…[/]\n"))

    try:
        agent = build_agent(approval_callback=lambda _n, _a: True)
    except EnvironmentError as exc:
        console.print(f"[red]配置错误: {exc}[/]"); return 1

    session = AgentSession(agent, context_manager=ContextManager(max_tokens=8000), long_term_memory=VectorMemory())

    with console.status("  [bold bright_green]● 执行中…[/]", spinner="dots"):
        try:
            answer = session.ask(task)
        except RuntimeError as exc:
            console.print(f"\n  [red]错误: {exc}[/]"); return 1

    _cli_output("🤖 Result", answer)

    if session.change_tracker.has_changes:
        console.print(Panel(session.describe_changes(), title="📝 修改文件", border_style="yellow"))

    console.print(Panel(session.describe_trace(), title="📍 运行轨迹", border_style="bright_cyan"))
    return 0


# ============================================================
# Web mode
# ============================================================

def run_web(port: int = 8080, host: str = "0.0.0.0") -> None:
    try:
        import uvicorn as _uvicorn
    except ImportError:
        console.print("[red]uvicorn 未在当前 Python 环境中找到。[/]")
        console.print("[yellow]请使用虚拟环境启动: .venv/bin/python main.py --web[/]")
        console.print("[dim]或安装: .venv/bin/pip install uvicorn[/]")
        raise SystemExit(1)

    _kill_port(port)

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

    try:
        _uvicorn.run(app, host=host, port=port, log_level="warning")
    except KeyboardInterrupt:
        console.print("\n[yellow]Server stopped.[/]")


# ============================================================
# Menu
# ============================================================

def show_mode_menu() -> str | None:
    show_banner_big()
    console.print(Text.from_markup("\n[bold]请选择运行模式:[/]\n"))
    console.print("  [bright_green]1.[/] [bold]CLI[/]   [dim]— 多轮交互对话[/]")
    console.print("          [dim italic]python main.py --cli[/]")
    console.print("  [bright_green]2.[/] [bold]Solo[/]  [dim]— 一次性任务，执行完退出[/]")
    console.print("          [dim italic]python main.py --solo \"...\"[/]")
    console.print("  [bright_green]3.[/] [bold]Web[/]   [dim]— 启动 Web UI 后端 + 前端浏览器[/]")
    console.print("          [dim italic]python main.py --web[/]")
    console.print(f"\n  [bold yellow]q.[/] [bold]Quit[/]  [dim]— 退出[/]")
    console.print("")

    while True:
        try:
            c = console.input("[bold]请输入选项 (1/2/3/q):[/] ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return None
        if c in {"1", "cli"}: return "cli"
        if c in {"2", "solo"}: return "solo"
        if c in {"3", "web"}: return "web"
        if c in {"q", "quit", "exit"}: return None
        console.print("[dim]请选择 1, 2, 3 或 q。[/]")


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
    if choice is None: console.print("[yellow]再见。[/]"); return 0
    if choice == "cli": run_cli()
    elif choice == "solo":
        try:
            t = console.input("[bold]请输入一次性任务:[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if t: run_solo(t)
    elif choice == "web": run_web()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
