"""Mini Coding Agent — unified entrypoint with modern Terminal UX."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel

from agent import Agent, ApprovalCallback
from coding_agent.config import load_config
from coding_agent.repositories import ConversationMigrationError, MySQLConversationRepository
from coding_agent.repositories.migration import migrate_conversations_from_json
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

from cli.theme import DIM, MUTED, ACCENT, SUCCESS, WARNING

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
from cli.widgets import Stopwatch, tools_table
from cli.render import (
    render_banner,
    render_tools,
    render_help,
    render_user_input,
    render_thinking,
    render_tool_call,
    render_approval,
    render_final_answer,
    render_summary,
    render_status,
    render_error,
    render_context,
    render_memory,
    render_trace,
    render_report,
    render_changes,
)

console = Console()


# ============================================================
# Shared helpers (untouched core logic)
# ============================================================


def parse_command(text: str) -> str | None:
    s = text.strip()
    n = s.casefold()
    if n in {"exit", "quit"}:
        return f"/{n}"
    if s.startswith("/"):
        c, sep, r = s.partition(" ")
        return f"{c.casefold()}{sep}{r}" if sep else c.casefold()
    return None


def split_command(command: str) -> tuple[str, str]:
    n, s, r = command.partition(" ")
    return n, r if s else ""


def _role_content(m: Any) -> tuple[str | None, Any]:
    if isinstance(m, dict):
        return m.get("role"), m.get("content")
    return "assistant", getattr(m, "content", None)


def build_agent(approval_callback: ApprovalCallback | None = None) -> Agent:
    r = ToolRegistry()
    for t in (list_dir, read_file, write_file, edit_file, apply_patch, bash, git_status, git_diff):
        r.register(t)
    return Agent(LLMClient(), r, SYSTEM_PROMPT, approval_callback=approval_callback)


def format_history(messages: list[Any], max_chars: int = 80) -> str:
    lines: list[str] = []
    for m in messages:
        role, content = _role_content(m)
        if role not in {"user", "assistant"} or not content:
            continue
        s = " ".join(str(content).split())
        if len(s) > max_chars:
            s = s[: max_chars - 3] + "..."
        lbl = "用户" if role == "user" else "助手"
        lines.append(f"{len(lines) + 1}. {lbl}: {s}")
    return "\n".join(lines) if lines else "暂无对话历史。"


def _kill_port(port: int) -> None:
    try:
        out = (
            subprocess.check_output(["lsof", "-ti", f":{port}"], stderr=subprocess.DEVNULL)
            .decode()
            .strip()
        )
        for pid in out.split():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except (OSError, ValueError):
                pass
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass


def _yes_no(prompt: str, cancel_msg: str) -> bool:
    """Legacy yes/no prompt — kept for test compatibility with monkeypatched input()."""
    while True:
        try:
            a = input(prompt).strip().casefold()
        except (EOFError, KeyboardInterrupt):
            console.print(f"\n{cancel_msg}")
            return False
        if a in {"yes", "y"}:
            return True
        if a in {"no", "n"}:
            return False


def rollback_with_confirmation(session, confirm=None):
    """Public API for test compatibility."""
    if not session.change_tracker.has_changes:
        return session.rollback()
    console.print(session.describe_changes())
    if confirm is None:
        confirm = lambda: bool(
            _yes_no("[bold yellow]确认回滚以上文件？[/] (yes/no): ", "未获得确认，已取消回滚。")
        )
    return "已取消回滚，文件未发生变化。" if not confirm() else session.rollback()


def forget_all_with_confirmation(session, confirm=None):
    """Public API for test compatibility."""
    if confirm is None:
        confirm = lambda: bool(_yes_no("确认清空？ (yes/no): ", "已取消"))
    return "已取消清空长期记忆。" if not confirm() else session.forget_all_memories()


# CLI approval — prints plan then asks via render_approval (getch y/n)
def cli_approval_callback(tool_name: str, args: dict[str, Any]) -> bool:
    """Ask for approval. Prints plan + syntax, then uses getch y/n."""
    plan = json.dumps(args, ensure_ascii=False, indent=2)
    console.print(f"\n[yellow]⚠ {tool_name}[/]", style="")
    console.print(plan[:500])
    # Show syntax for write/edit content
    if tool_name in {"edit_file", "apply_patch"} and "patch" in args:
        from rich.syntax import Syntax

        console.print(Syntax(args.get("patch", ""), "diff", theme="monokai", line_numbers=False))
    elif tool_name == "write_file":
        from rich.syntax import Syntax

        lang = "python" if args.get("path", "").endswith(".py") else "text"
        console.print(Syntax(args.get("content", ""), lang, theme="monokai"))
    return render_approval(tool_name, args)


def run_cli() -> None:
    try:
        agent = build_agent(approval_callback=cli_approval_callback)
    except EnvironmentError as exc:
        console.print(f"配置错误: {exc}")
        return

    ctx = ContextManager(max_tokens=8000)
    session = AgentSession(agent, context_manager=ctx, long_term_memory=VectorMemory())

    render_banner(
        model=agent.llm.model if hasattr(agent.llm, "model") else "",
        workspace=str(os.getcwd()),
        memory=True,
        approval=True,
    )

    while True:
        try:
            user = console.input(f"[bold {ACCENT}]  You >[/] ").rstrip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n")
            return

        if not user:
            continue

        # ---- handle slash commands ----
        cmd = parse_command(user)
        if cmd:
            cname, arg = split_command(cmd)
            if cname in {"/help", "/h"}:
                render_help()
            elif cname in {"/tools", "/skills"}:
                render_tools()
            elif cname == "/history":
                console.print(format_history(session.messages))
            elif cname == "/trace":
                render_trace(session.describe_trace())
            elif cname == "/report":
                render_report(session.generate_report())
            elif cname == "/context":
                render_context(
                    token_count=ctx._tokens(session.messages, ctx._encoding()),
                    max_tokens=ctx.max_tokens,
                    message_count=len(session.messages),
                )
            elif cname == "/context-detail":
                render_trace(session.describe_context_detail())
            elif cname == "/changes":
                render_changes(session.describe_changes())
            elif cname == "/rollback":
                console.print(rollback_with_confirmation(session))
            elif cname == "/memory":
                try:
                    records = (
                        session.long_term_memory.list_memories() if session.long_term_memory else []
                    )
                    render_memory([r.get("text", "") for r in records])
                except Exception:
                    console.print("No memory store available.", style=DIM)
            elif cname == "/remember":
                console.print(session.remember(arg))
            elif cname in {"/search", "/search-memory"}:
                render_memory(
                    [r.get("text", "") for r in session.long_term_memory.search_memory(arg.strip())]
                ) if session.long_term_memory else None
            elif cname in {"/semantic", "/semantic-memory"}:
                console.print(session.semantic_search_memories(arg.strip()))
            elif cname == "/forget":
                console.print(session.forget_memory(arg.strip()))
            elif cname == "/forget-all":
                console.print(forget_all_with_confirmation(session))
            elif cname == "/clear":
                session.clear()
                console.print("Session cleared.", style=SUCCESS)
            elif cname == "/new":
                session = AgentSession(agent, context_manager=ctx, long_term_memory=VectorMemory())
                console.print("New session created.", style=SUCCESS)
            elif cname in {"/exit", "/quit"}:
                return
            else:
                console.print(f"Unknown: {cname}. /help for commands.", style=DIM)
            continue

        # ---- Agent task ----
        render_user_input(user)
        render_thinking()

        total_tools = 0
        changed_files: list[str] = []
        test_result = ""
        iteration_num = 0
        start_time = time.monotonic()

        try:
            # We need to instrument the agent's tool calls to capture timing and output.
            # Rather than modifying Agent, we use the trace object after the fact.
            answer = session.ask(user)
        except RuntimeError as exc:
            render_error("Runtime Error", str(exc))
            continue

        # ---- Render tool call results from trace ----
        trace = session.last_trace
        if trace:
            for ev in trace.events:
                if ev.kind == "tool_call":
                    tool_name = ev.tool_name or "unknown"
                    args = {}
                    # We don't have easy access to raw args here, but we can approximate
                    result_text = ""
                    # find the matching tool_result
                    for rv in trace.events:
                        if rv.kind == "tool_result" and rv.tool_name == tool_name:
                            result_text = rv.result_summary
                            break
                    # Determine success
                    success = True
                    if hasattr(rv, "status"):
                        success = rv.status not in ("failed", "canceled", "pytest_failed")
                    elapsed = (time.monotonic() - start_time) * 1000  # rough
                    total_tools += 1
                    # Build args dict from trace
                    if tool_name == "bash" and "command" in ev.args_summary:
                        args["command"] = (
                            ev.args_summary.split("command=", 1)[-1].split(",")[0].strip()
                            if "command=" in ev.args_summary
                            else ""
                        )
                    elif "path=" in ev.args_summary:
                        path = ev.args_summary.split("path=", 1)[-1].split(",")[0].strip()
                        args["path"] = path
                    render_tool_call(tool_name, args, success, elapsed, result=result_text)
                    if not success and "pytest" in result_text.lower():
                        test_result = result_text[:100]

            iteration_num = sum(1 for e in trace.events if e.kind == "llm")
            changed_files = trace.changed_files

        render_final_answer(answer)

        if changed_files or test_result:
            render_summary(answer, changed_files=changed_files, test_result=test_result)

        render_status(
            iteration=iteration_num,
            max_iter=15,
            total_tools=total_tools,
            messages_count=len(session.messages),
            model=agent.llm.model if hasattr(agent.llm, "model") else "",
        )


# ============================================================
# Solo mode
# ============================================================


def run_solo(task: str) -> int:
    render_banner(model="", workspace=str(os.getcwd()), memory=False, approval=False)
    console.print(f"  Solo", style=f"bold {ACCENT}")
    console.print(f"  {task}\n", style=DIM)

    try:
        agent = build_agent(approval_callback=lambda _n, _a: True)
    except EnvironmentError as exc:
        console.print(f"[red]{exc}[/]")
        return 1

    session = AgentSession(
        agent, context_manager=ContextManager(max_tokens=8000), long_term_memory=VectorMemory()
    )

    render_thinking()
    try:
        answer = session.ask(task)
    except RuntimeError as exc:
        render_error("Runtime Error", str(exc))
        return 1

    render_final_answer(answer)

    if session.change_tracker.has_changes:
        render_changes(session.describe_changes())

    console.print("\n")
    return 0


# ============================================================
# Web mode
# ============================================================


def _frontend_project_dir() -> Path:
    return Path(__file__).resolve().parent / "web" / "frontend"


def build_frontend_assets() -> Path:
    frontend_dir = _frontend_project_dir()
    dist_dir = frontend_dir / "dist"
    package_json = frontend_dir / "package.json"
    if not package_json.exists():
        raise RuntimeError(f"frontend package not found: {package_json}")
    result = subprocess.run(["npm", "run", "build"], cwd=frontend_dir, check=False)
    if result.returncode != 0:
        raise RuntimeError("frontend build failed")
    return dist_dir


def run_web(
    *,
    workspace: str | Path = ".",
    port: int | None = None,
    host: str | None = None,
    log_level: str | None = None,
    build_frontend: bool = True,
) -> None:
    try:
        import uvicorn as _uvicorn
    except ImportError:
        console.print("[red]uvicorn not found. Use: python main.py web[/]")
        raise SystemExit(1)

    config = load_config(workspace_root=workspace, host=host, port=port, log_level=log_level)
    dist_dir = build_frontend_assets() if build_frontend else _frontend_project_dir() / "dist"
    from web.backend.app import create_app

    app = create_app(data_root=config.data_dir, static_dir=dist_dir, serve_frontend=True)

    console.print(f"  Web  http://{config.host}:{config.port}", style=ACCENT)
    console.print(f"  Workspace {config.workspace_root}\n", style=DIM)

    try:
        _uvicorn.run(app, host=config.host, port=config.port, log_level=config.log_level)
    except KeyboardInterrupt:
        console.print("\nServer stopped.", style=WARNING)


# ============================================================
# Menu
# ============================================================


def show_mode_menu() -> str | None:
    render_banner(model="", workspace=str(os.getcwd()), memory=True, approval=True)
    console.print("\n  [1] CLI   Interactive chat", style="white")
    console.print("  [2] Solo  One-shot task", style="white")
    console.print("  [3] Web   Start web server", style="white")
    console.print("  [q] Quit\n", style=DIM)

    while True:
        try:
            c = console.input(f"  [{ACCENT}]>[/] ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return None
        if c in {"1", "cli"}:
            return "cli"
        if c in {"2", "solo"}:
            return "solo"
        if c in {"3", "web"}:
            return "web"
        if c in {"q", "quit", "exit"}:
            return None
        console.print("  1, 2, 3 or q.", style=DIM)


# ============================================================
# Main entrypoint
# ============================================================


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="coding-agent")
    subcommands = p.add_subparsers(dest="mode")

    subcommands.add_parser("cli", help="start the interactive Rich CLI")

    solo = subcommands.add_parser("solo", help="run one task and exit")
    solo.add_argument("task", metavar="TASK")

    web = subcommands.add_parser("web", help="build and serve the Web Workspace")
    web.add_argument("--workspace", default=".", help="workspace root for data and tools")
    web.add_argument("--host", default=None, help="bind host, defaults to HOST or 127.0.0.1")
    web.add_argument("--port", type=int, default=None, help="bind port, defaults to PORT or 8000")
    web.add_argument("--log-level", default=None, help="uvicorn log level")
    web.add_argument(
        "--no-build", action="store_true", help="serve an existing web/frontend/dist build"
    )

    migrate = subcommands.add_parser(
        "migrate-conversations", help="migrate Web conversations from JSON to MySQL"
    )
    migrate.add_argument("--from-json", action="store_true", required=True)
    migrate.add_argument("--dry-run", action="store_true")
    migrate.add_argument("--data-dir", default=None)
    migrate.add_argument("--limit", type=int, default=None)

    # Backward-compatible flags used by earlier docs and tests.
    p.add_argument("--cli", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--solo", type=str, metavar="TASK", help=argparse.SUPPRESS)
    p.add_argument("--web", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--port", type=int, default=None, help=argparse.SUPPRESS)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.solo is not None:
        return run_solo(args.solo)
    if args.web:
        run_web(port=args.port)
        return 0
    if args.cli:
        run_cli()
        return 0

    if args.mode == "solo":
        return run_solo(args.task)
    if args.mode == "web":
        run_web(
            workspace=args.workspace,
            host=args.host,
            port=args.port,
            log_level=args.log_level,
            build_frontend=not args.no_build,
        )
        return 0
    if args.mode == "migrate-conversations":
        try:
            config = load_config(data_dir=args.data_dir)
            stats = migrate_conversations_from_json(
                source_data_dir=args.data_dir or config.data_dir,
                target_repository=MySQLConversationRepository(config),
                dry_run=args.dry_run,
                limit=args.limit,
            )
        except (ConversationMigrationError, EnvironmentError) as exc:
            console.print(f"[red]migration failed:[/] {exc}")
            return 1
        except Exception as exc:
            console.print(f"[red]migration failed:[/] {type(exc).__name__}")
            return 1
        console.print(json.dumps(stats.as_dict(), ensure_ascii=False, sort_keys=True))
        return 1 if stats.conflicted or stats.failed else 0
    if args.mode == "cli":
        run_cli()
        return 0

    choice = show_mode_menu()
    if choice is None:
        return 0
    if choice == "cli":
        run_cli()
    elif choice == "solo":
        try:
            t = console.input(f"  [{ACCENT}]Task:[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if t:
            run_solo(t)
    elif choice == "web":
        run_web()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
