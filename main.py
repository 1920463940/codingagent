"""Command-line entrypoint for Mini Coding Agent."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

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
from prompts import SYSTEM_PROMPT
from session import AgentSession
from tools import ToolRegistry

HELP_TEXT = """可用命令：
/help     显示帮助
/history  显示用户和助手的对话摘要
/trace    显示最近一次任务的运行轨迹
/report   生成最近一次任务的 Markdown 报告
/context  显示当前上下文统计
/context-detail 显示最近一次上下文裁剪详情
/changes  显示最近一次 Agent 修改的文件
/rollback 确认后回滚最近一次 Agent 修改
/clear    清空当前会话上下文
/new      创建一个新会话
/exit     退出程序
/quit     退出程序"""


def parse_command(text: str) -> str | None:
    normalized = text.strip().casefold()
    if normalized in {"exit", "quit"}:
        return f"/{normalized}"
    if normalized.startswith("/"):
        return normalized
    return None


def _message_role_content(message: Any) -> tuple[str | None, Any]:
    if isinstance(message, dict):
        return message.get("role"), message.get("content")
    return "assistant", getattr(message, "content", None)


def format_history(messages: list[Any], max_chars: int = 80) -> str:
    lines: list[str] = []
    for message in messages:
        role, content = _message_role_content(message)
        if role not in {"user", "assistant"} or not content:
            continue
        summary = " ".join(str(content).split())
        if len(summary) > max_chars:
            summary = summary[: max(0, max_chars - 3)] + "..."
        label = "用户" if role == "user" else "助手"
        lines.append(f"{len(lines) + 1}. {label}: {summary}")
    return "\n".join(lines) if lines else "暂无对话历史。"


def format_approval_plan(
    tool_name: str,
    args: dict[str, Any],
    max_chars: int = 800,
) -> str:
    """Build a bounded, human-readable preview for a write operation."""
    serialized = json.dumps(args, ensure_ascii=False, indent=2)
    if len(serialized) > max_chars:
        serialized = serialized[:max_chars] + "\n...（计划内容已截断）"
    return (
        "\nAgent 准备执行会修改文件的工具：\n"
        f"工具: {tool_name}\n"
        f"修改计划:\n{serialized}"
    )


def cli_approval_callback(tool_name: str, args: dict[str, Any]) -> bool:
    """Ask the terminal user to approve one write operation."""
    print(format_approval_plan(tool_name, args))
    while True:
        try:
            answer = input("是否允许执行？请输入 yes/no: ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            print("\n未获得确认，已取消修改。")
            return False
        if answer in {"yes", "y"}:
            return True
        if answer in {"no", "n"}:
            return False
        print("请输入 yes 或 no。")


def rollback_with_confirmation(
    session: AgentSession,
    confirm: Callable[[], bool] | None = None,
) -> str:
    """Confirm and roll back the current session's most recent change set."""
    if not session.change_tracker.has_changes:
        return session.rollback()

    print(session.describe_changes())
    if confirm is None:
        confirm = _prompt_rollback
    if not confirm():
        return "已取消回滚，文件未发生变化。"
    return session.rollback()


def _prompt_rollback() -> bool:
    while True:
        try:
            answer = input("确认回滚以上文件？请输入 yes/no: ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            print("\n未获得确认，已取消回滚。")
            return False
        if answer in {"yes", "y"}:
            return True
        if answer in {"no", "n"}:
            return False
        print("请输入 yes 或 no。")


def build_agent(approval_callback: ApprovalCallback | None = None) -> Agent:
    registry = ToolRegistry()
    for tool in (
        list_dir,
        read_file,
        write_file,
        edit_file,
        apply_patch,
        bash,
        git_status,
        git_diff,
    ):
        registry.register(tool)
    return Agent(
        LLMClient(),
        registry,
        SYSTEM_PROMPT,
        approval_callback=approval_callback,
    )


def main() -> None:
    try:
        agent = build_agent(approval_callback=cli_approval_callback)
    except EnvironmentError as exc:
        print(f"配置错误: {exc}")
        return
    context_manager = ContextManager(max_tokens=8000)
    session = AgentSession(agent, context_manager=context_manager)
    print("Mini Coding Agent V1.4-C 已启动。输入 /help 查看命令。")
    while True:
        try:
            user_input = input("\n任务> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return
        if not user_input:
            continue

        command = parse_command(user_input)
        if command:
            if command == "/help":
                print(HELP_TEXT)
            elif command == "/history":
                print(format_history(session.messages))
            elif command == "/trace":
                print(session.describe_trace())
            elif command == "/report":
                print(session.generate_report())
            elif command == "/context":
                print(session.describe_context())
            elif command == "/context-detail":
                print(session.describe_context_detail())
            elif command == "/changes":
                print(session.describe_changes())
            elif command == "/rollback":
                print(rollback_with_confirmation(session))
            elif command == "/clear":
                session.clear()
                print("当前会话已清空。")
            elif command == "/new":
                session = AgentSession(agent, context_manager=context_manager)
                print("已创建新会话。")
            elif command in {"/exit", "/quit"}:
                print("再见。")
                return
            else:
                print(f"未知命令: {command}。输入 /help 查看可用命令。")
            continue

        try:
            print(session.ask(user_input))
        except RuntimeError as exc:
            print(f"配置错误: {exc}")


if __name__ == "__main__":
    main()
