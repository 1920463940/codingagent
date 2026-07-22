"""Check that the classroom demo assets are present."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = (
    "docs/demo-script.md",
    "demo_workspace",
    "demo_workspace/calculator.py",
    "demo_workspace/tests/test_calculator.py",
    "scripts/run_evals.py",
    ".cnb.yml",
    "README.md",
)

README_MARKERS = (
    "演示与答辩流程",
    "docs/demo-script.md",
    "python main.py",
    "python scripts/demo_check.py",
    "python scripts/run_evals.py",
)


def check_project(root: Path = PROJECT_ROOT) -> list[str]:
    """Return human-readable errors for missing demo requirements."""
    errors: list[str] = []
    for relative_path in REQUIRED_FILES:
        if not (root / relative_path).exists():
            errors.append(f"missing required demo file or directory: {relative_path}")

    readme = root / "README.md"
    if readme.exists():
        content = readme.read_text(encoding="utf-8", errors="replace")
        for marker in README_MARKERS:
            if marker not in content:
                errors.append(f"README.md is missing demo marker: {marker}")
    return errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Mini Coding Agent demo assets.")
    parser.add_argument(
        "--root",
        default=str(PROJECT_ROOT),
        help="project root, defaults to the repository containing this script",
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    errors = check_project(root)
    if errors:
        print("FAIL demo_check")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS demo_check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
