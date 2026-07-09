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
from memory import VectorMemory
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
/memory   列出长期记忆
/remember <内容> 手动保存一条长期记忆
/search-memory <关键词> 关键词搜索长期记忆
/semantic-memory <问题> 语义搜索长期记忆
/forget <id> 删除指定长期记忆
/forget-all 确认后清空全部长期记忆
/clear    清空当前会话上下文
/new      创建一个新会话
/exit     退出程序
/quit     退出程序"""


def parse_command(text: str) -> str | None:
    """Parse a slash command while preserving command arguments verbatim."""
    stripped = text.strip()
    normalized = stripped.casefold()
    if normalized in {"exit", "quit"}:
        return f"/{normalized}"
    if stripped.startswith("/"):
        command, separator, rest = stripped.partition(" ")
        if separator:
            return f"{command.casefold()}{separator}{rest}"
        return command.casefold()
    return None


def split_command(command: str) -> tuple[str, str]:
    """Return normalized command name and original argument text."""
    name, separator, rest = command.partition(" ")
    return name, rest if separator else ""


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
    return _prompt_yes_no("是否允许执行？请输入 yes/no: ", cancel_message="未获得确认，已取消修改。")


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


def forget_all_with_confirmation(
    session: AgentSession,
    confirm: Callable[[], bool] | None = None,
) -> str:
    """Confirm before clearing all persistent long-term memories."""
    print(session.describe_memories())
    if confirm is None:
        confirm = _prompt_forget_all
    if not confirm():
        return "已取消清空长期记忆。"
    return session.forget_all_memories()


def _prompt_rollback() -> bool:
    return _prompt_yes_no("确认回滚以上文件？请输入 yes/no: ", cancel_message="未获得确认，已取消回滚。")


def _prompt_forget_all() -> bool:
    return _prompt_yes_no("确认清空全部长期记忆？请输入 yes/no: ", cancel_message="未获得确认，已取消清空。")


def _prompt_yes_no(prompt: str, cancel_message: str) -> bool:
    while True:
        try:
            answer = input(prompt).strip().casefold()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{cancel_message}")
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
    long_term_memory = VectorMemory()
    session = AgentSession(
        agent,
        context_manager=context_manager,
        long_term_memory=long_term_memory,
    )
    print("Mini Coding Agent V1.10 已启动。输入 /help 查看命令。")
    while True:
        try:
            user_input = input("\n任务> ")
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return
        if not user_input.strip():
            continue

        command = parse_command(user_input)
        if command:
            command_name, argument = split_command(command)
            if command_name == "/help":
                print(HELP_TEXT)
            elif command_name == "/history":
                print(format_history(session.messages))
            elif command_name == "/trace":
                print(session.describe_trace())
            elif command_name == "/report":
                print(session.generate_report())
            elif command_name == "/context":
                print(session.describe_context())
            elif command_name == "/context-detail":
                print(session.describe_context_detail())
            elif command_name == "/changes":
                print(session.describe_changes())
            elif command_name == "/rollback":
                print(rollback_with_confirmation(session))
            elif command_name == "/memory":
                print(session.describe_memories())
            elif command_name == "/remember":
                print(session.remember(argument))
            elif command_name == "/search-memory":
                print(session.search_memories(argument.strip()))
            elif command_name == "/semantic-memory":
                print(session.semantic_search_memories(argument.strip()))
            elif command_name == "/forget":
                print(session.forget_memory(argument.strip()))
            elif command_name == "/forget-all":
                print(forget_all_with_confirmation(session))
            elif command_name == "/clear":
                session.clear()
                print("当前会话已清空。")
            elif command_name == "/new":
                session = AgentSession(
                    agent,
                    context_manager=context_manager,
                    long_term_memory=long_term_memory,
                )
                print("已创建新会话。")
            elif command_name in {"/exit", "/quit"}:
                print("再见。")
                return
            else:
                print(f"未知命令: {command_name}。输入 /help 查看可用命令。")
            continue

        try:
            print(session.ask(user_input.strip()))
        except RuntimeError as exc:
            print(f"配置错误: {exc}")


if __name__ == "__main__":
    main()
