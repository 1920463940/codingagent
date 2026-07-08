"""Run offline Mini Coding Agent eval cases."""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from eval_cases.common import EvalResult  # noqa: E402

EVAL_CASES_DIR = PROJECT_ROOT / "eval_cases"
SKIPPED_MODULES = {"__init__", "common"}


def discover_eval_case_names(eval_dir: Path = EVAL_CASES_DIR) -> list[str]:
    return sorted(
        path.stem
        for path in eval_dir.glob("*.py")
        if path.stem not in SKIPPED_MODULES and not path.stem.startswith("_")
    )


def load_eval_modules(names: Sequence[str] | None = None) -> list[ModuleType]:
    case_names = list(names) if names is not None else discover_eval_case_names()
    return [importlib.import_module(f"eval_cases.{name}") for name in case_names]


def run_all_evals(
    modules: Sequence[ModuleType] | None = None,
) -> list[EvalResult]:
    eval_modules = list(modules) if modules is not None else load_eval_modules()
    results: list[EvalResult] = []
    for module in eval_modules:
        run_case = getattr(module, "run_case", None)
        if not callable(run_case):
            results.append(
                EvalResult(
                    name=getattr(module, "__name__", "unknown"),
                    passed=False,
                    reason="模块没有可调用的 run_case()",
                )
            )
            continue
        try:
            result = run_case()
        except Exception as exc:
            result = EvalResult(
                name=getattr(module, "CASE_NAME", module.__name__),
                passed=False,
                reason=f"{type(exc).__name__}: {exc}",
            )
        results.append(result)
    return results


def print_results(results: Sequence[EvalResult]) -> None:
    for result in results:
        if result.passed:
            print(f"PASS {result.name}")
            continue
        print(f"FAIL {result.name}: {result.reason}")
        if result.steps:
            print("  steps:")
            for step in result.steps:
                print(f"  - {step}")


def exit_code_for(results: Sequence[EvalResult]) -> int:
    return 0 if all(result.passed for result in results) else 1


def main(
    argv: Sequence[str] | None = None,
    modules: Sequence[ModuleType] | None = None,
    printer: Callable[[Sequence[EvalResult]], None] = print_results,
) -> int:
    parser = argparse.ArgumentParser(description="Run offline Mini Coding Agent evals.")
    parser.add_argument(
        "cases",
        nargs="*",
        help="可选 eval case 名称；默认运行全部 eval_cases/*.py",
    )
    args = parser.parse_args(argv)

    selected_modules = modules
    if selected_modules is None:
        selected_modules = load_eval_modules(args.cases or None)
    results = run_all_evals(selected_modules)
    printer(results)
    return exit_code_for(results)


if __name__ == "__main__":
    raise SystemExit(main())

