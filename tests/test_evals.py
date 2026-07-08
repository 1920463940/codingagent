from types import ModuleType, SimpleNamespace

from eval_cases.common import EvalResult, ScriptedLLM, assistant_answer, tool_call
from eval_cases import patch_fail_recover, summary_context_observability, write_rejected_continue
from scripts import run_evals


def test_scripted_llm_returns_answers_and_tool_calls():
    llm = ScriptedLLM(
        [
            SimpleNamespace(tool_calls=[tool_call("1", "read_file", {"path": "a.py"})]),
            assistant_answer("done"),
        ]
    )

    first = llm.chat(messages=[], tools=[])
    second = llm.chat(messages=[], tools=[])

    assert first.tool_calls[0].function.name == "read_file"
    assert '"path": "a.py"' in first.tool_calls[0].function.arguments
    assert second.content == "done"
    assert len(llm.calls) == 2


def test_run_evals_discovers_eval_cases():
    names = run_evals.discover_eval_case_names()

    assert {
        "simple_bug_fix",
        "multi_file_read_single_file_edit",
        "write_rejected_continue",
        "patch_fail_recover",
        "pytest_fail_then_fix",
        "summary_context_observability",
    }.issubset(set(names))


def module_with_result(name: str, passed: bool) -> ModuleType:
    module = ModuleType(name)
    module.CASE_NAME = name
    module.run_case = lambda: EvalResult(name=name, passed=passed, reason="" if passed else "boom")
    return module


def test_run_evals_returns_zero_when_all_cases_pass():
    exit_code = run_evals.main(
        argv=[],
        modules=[module_with_result("ok", True)],
        printer=lambda _results: None,
    )

    assert exit_code == 0


def test_run_evals_returns_nonzero_when_any_case_fails():
    exit_code = run_evals.main(
        argv=[],
        modules=[module_with_result("ok", True), module_with_result("bad", False)],
        printer=lambda _results: None,
    )

    assert exit_code == 1


def test_write_rejected_continue_eval_does_not_modify_file():
    result = write_rejected_continue.run_case()

    assert result.passed is True


def test_patch_fail_recover_eval_does_not_leave_partial_patch():
    result = patch_fail_recover.run_case()

    assert result.passed is True


def test_summary_context_observability_eval_preserves_context_features():
    result = summary_context_observability.run_case()

    assert result.passed is True
