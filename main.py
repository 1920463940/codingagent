"""Command-line entrypoint for Mini Coding Agent."""

from __future__ import annotations

from agent import Agent
from coding_tools import bash, edit_file, list_dir, read_file, write_file
from llm import LLMClient
from prompts import SYSTEM_PROMPT
from tools import ToolRegistry


def build_agent() -> Agent:
    registry = ToolRegistry()
    for tool in (list_dir, read_file, write_file, edit_file, bash):
        registry.register(tool)
    return Agent(LLMClient(), registry, SYSTEM_PROMPT)


def main() -> None:
    try:
        agent = build_agent()
    except EnvironmentError as exc:
        print(f"配置错误: {exc}")
        return
    print("Mini Coding Agent 已启动。输入 exit 或 quit 退出。")
    while True:
        try:
            user_input = input("\n任务> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return
        if user_input.casefold() in {"exit", "quit"}:
            print("再见。")
            return
        if not user_input:
            continue
        try:
            print(agent.run(user_input))
        except RuntimeError as exc:
            print(f"配置错误: {exc}")


if __name__ == "__main__":
    main()
