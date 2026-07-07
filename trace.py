"""In-memory task trace and Markdown report helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_SUMMARY_CHARS = 240
MAX_REPORT_CHARS = 600
HIDDEN_ARGUMENT_KEYS = {"content", "patch", "old", "new"}


def summarize_text(value: Any, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Return a compact single-line summary without dumping large content."""
    text = " ".join(str(value).split())
    if len(text) <= max_chars:
        return text
    return text[: max(0, max_chars - 12)] + "...[已截断]"


def summarize_args(args: dict[str, Any], max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Summarize tool args while hiding large write payloads."""
    parts: list[str] = []
    for key, value in args.items():
        if key in HIDDEN_ARGUMENT_KEYS:
            parts.append(f"{key}=<已隐藏 {len(str(value))} 字符>")
        else:
            parts.append(f"{key}={summarize_text(value, 80)}")
    return summarize_text(", ".join(parts) if parts else "无参数", max_chars)


@dataclass(frozen=True)
class TraceEvent:
    """One user-visible step in an Agent task."""

    kind: str
    status: str
    tool_name: str | None = None
    args_summary: str = ""
    result_summary: str = ""

    def describe(self) -> str:
        if self.kind == "llm":
            return f"LLM 第 {self.status} 轮思考"
        if self.kind == "tool_call":
            return f"调用工具 {self.tool_name}: {self.args_summary}"
        if self.kind == "approval":
            return f"写入确认 {self.tool_name}: {self.status}"
        if self.kind == "tool_result":
            return f"工具结果 {self.tool_name} [{self.status}]: {self.result_summary}"
        if self.kind == "final":
            return f"最终回答: {self.result_summary}"
        return summarize_text(self.result_summary or self.status)


@dataclass
class TaskTrace:
    """Trace for the latest AgentSession.ask() task."""

    user_input: str
    events: list[TraceEvent] = field(default_factory=list)
    final_answer: str = ""
    changed_files: list[str] = field(default_factory=list)

    def record_llm_iteration(self, iteration: int) -> None:
        self.events.append(TraceEvent(kind="llm", status=str(iteration)))

    def record_tool_call(self, tool_name: str, args: dict[str, Any]) -> None:
        self.events.append(
            TraceEvent(
                kind="tool_call",
                status="called",
                tool_name=tool_name,
                args_summary=summarize_args(args),
            )
        )

    def record_approval(self, tool_name: str, approved: bool, reason: str = "") -> None:
        status = "yes" if approved else "no"
        if reason:
            status = f"{status} ({summarize_text(reason, 80)})"
        self.events.append(
            TraceEvent(kind="approval", status=status, tool_name=tool_name)
        )

    def record_tool_result(
        self,
        tool_name: str,
        result: str,
        status: str = "ok",
    ) -> None:
        self.events.append(
            TraceEvent(
                kind="tool_result",
                status=status,
                tool_name=tool_name,
                result_summary=summarize_text(result),
            )
        )

    def record_final_answer(self, answer: str) -> None:
        self.final_answer = answer
        self.events.append(
            TraceEvent(
                kind="final",
                status="done",
                result_summary=summarize_text(answer),
            )
        )

    def set_changed_files(self, paths: list[str]) -> None:
        self.changed_files = list(dict.fromkeys(paths))

    def describe(self) -> str:
        if not self.events and not self.final_answer:
            return "最近一次任务还没有可显示的运行轨迹。"

        lines = [
            "最近一次任务运行轨迹：",
            f"- 用户任务: {summarize_text(self.user_input)}",
        ]
        for index, event in enumerate(self.events, start=1):
            lines.append(f"{index}. {event.describe()}")
        if self.changed_files:
            lines.append("- 修改文件: " + ", ".join(self.changed_files))
        else:
            lines.append("- 修改文件: 无")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        if not self.events and not self.final_answer:
            return "当前会话还没有可生成报告的任务轨迹。"

        tool_steps = [event for event in self.events if event.kind in {"tool_call", "tool_result", "approval"}]
        test_events = [
            event
            for event in self.events
            if event.tool_name == "bash" or "pytest" in event.result_summary.casefold()
        ]

        lines = [
            "# 任务报告",
            "",
            "## 用户目标",
            "",
            f"- {summarize_text(self.user_input, MAX_REPORT_CHARS)}",
            "",
            "## 执行过程",
            "",
        ]
        if tool_steps:
            lines.extend(f"- {event.describe()}" for event in tool_steps)
        else:
            lines.append("- 未调用工具，直接由模型回答。")

        lines.extend(["", "## 修改文件", ""])
        if self.changed_files:
            lines.extend(f"- {path}" for path in self.changed_files)
        else:
            lines.append("- 无")

        lines.extend(["", "## 测试结果", ""])
        if test_events:
            lines.extend(f"- {event.describe()}" for event in test_events)
        else:
            lines.append("- 未检测到测试命令。")

        lines.extend(
            [
                "",
                "## 最终回答",
                "",
                summarize_text(self.final_answer or "无最终回答。", MAX_REPORT_CHARS),
                "",
                "## 可选操作",
                "",
                "- 使用 `/changes` 查看最近一次修改文件。",
                "- 使用 `/rollback` 手动回滚最近一次 Agent 修改。",
                "- 使用 `git_status` / `git_diff` 审查工作区改动。",
            ]
        )
        return "\n".join(lines)
