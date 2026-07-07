import copy
import json
from types import SimpleNamespace

from agent import Agent, PYTEST_FAILURE_HINT
from trace import TaskTrace, summarize_args, summarize_text


def tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def answer(content):
    return SimpleNamespace(content=content, tool_calls=[])


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return next(self.responses)


class FakeTools:
    def __init__(self, result="ok"):
        self.result = result
        self.calls = []

    def to_schemas(self):
        return [{"type": "function"}]

    def invoke(self, name, args):
        self.calls.append((name, args))
        return self.result


def test_trace_records_regular_tool_call():
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[tool_call("1", "read_file", '{"path":"demo.py"}')],
            ),
            answer("done"),
        ]
    )
    trace = TaskTrace("read demo")

    Agent(llm, FakeTools("file content"), "system").run_messages(
        [{"role": "system", "content": "system"}],
        trace=trace,
    )

    output = trace.describe()
    assert "用户任务: read demo" in output
    assert "调用工具 read_file" in output
    assert "path=demo.py" in output
    assert "工具结果 read_file [ok]" in output
    assert "最终回答: done" in output


def test_trace_records_write_approval_yes():
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        json.dumps({"path": "demo.py", "content": "print(1)\n"}),
                    )
                ],
            ),
            answer("saved"),
        ]
    )
    trace = TaskTrace("write demo")

    Agent(
        llm,
        FakeTools("written"),
        "system",
        approval_callback=lambda name, args: True,
    ).run_messages([{"role": "system", "content": "system"}], trace=trace)

    output = trace.describe()
    assert "调用工具 write_file" in output
    assert "content=<已隐藏" in output
    assert "写入确认 write_file: yes" in output
    assert "工具结果 write_file [ok]: written" in output


def test_trace_records_write_approval_no():
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        json.dumps({"path": "demo.py", "old": "x", "new": "y"}),
                    )
                ],
            )
        ]
    )
    tools = FakeTools("should not run")
    trace = TaskTrace("edit demo")

    result = Agent(
        llm,
        tools,
        "system",
        approval_callback=lambda name, args: False,
    ).run_messages([{"role": "system", "content": "system"}], trace=trace)

    assert "已取消修改" in result
    assert tools.calls == []
    output = trace.describe()
    assert "写入确认 edit_file: no" in output
    assert "工具结果 edit_file [canceled]" in output


def test_trace_records_failed_pytest_summary():
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "bash",
                        '{"command":"python -m pytest tests -q"}',
                    )
                ],
            ),
            answer("tests failed"),
        ]
    )
    trace = TaskTrace("run tests")

    Agent(llm, FakeTools("exit_code: 1\nstdout:\nFAILED\nstderr:\n"), "system").run_messages(
        [{"role": "system", "content": "system"}],
        trace=trace,
    )

    report = trace.to_markdown()
    assert "工具结果 bash [pytest_failed]" in report
    assert PYTEST_FAILURE_HINT in report
    assert "## 测试结果" in report


def test_trace_summaries_are_bounded_and_hide_large_payloads():
    assert summarize_text("x" * 400, max_chars=40).endswith("[已截断]")

    summary = summarize_args(
        {
            "path": "demo.py",
            "patch": "+x\n" * 200,
            "content": "secret" * 200,
        },
        max_chars=160,
    )

    assert "path=demo.py" in summary
    assert "patch=<已隐藏" in summary
    assert "content=<已隐藏" in summary
    assert "secretsecret" not in summary


def test_markdown_report_contains_goal_steps_changes_and_final_answer():
    trace = TaskTrace("fix calculator")
    trace.record_tool_call("read_file", {"path": "calculator.py"})
    trace.record_tool_result("read_file", "def add...")
    trace.record_approval("apply_patch", True)
    trace.record_tool_result("apply_patch", "patched")
    trace.set_changed_files(["workspace_bug_demo/calculator.py"])
    trace.record_final_answer("fixed add")

    report = trace.to_markdown()

    assert "# 任务报告" in report
    assert "## 用户目标" in report
    assert "fix calculator" in report
    assert "## 执行过程" in report
    assert "apply_patch" in report
    assert "## 修改文件" in report
    assert "workspace_bug_demo/calculator.py" in report
    assert "## 最终回答" in report
    assert "fixed add" in report
