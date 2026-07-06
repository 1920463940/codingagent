"""Command-line entrypoint for Mini Coding Agent."""

from __future__ import annotations

from agent import Agent
from coding_tools import (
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


def build_agent() -> Agent:
    registry = ToolRegistry()
    for tool in (list_dir, read_file, write_file, edit_file, bash, git_status, git_diff):
        registry.register(tool)
    return Agent(LLMClient(), registry, SYSTEM_PROMPT)


def main() -> None:
    try:
        agent = build_agent()
    except EnvironmentError as exc:
        print(f"配置错误: {exc}")
        return
    context_manager = ContextManager(max_messages=20)
    session = AgentSession(agent, context_manager=context_manager)
    print("Mini Coding Agent V1.1 已启动。输入 /help 查看命令。")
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
