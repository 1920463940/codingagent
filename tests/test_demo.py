from pathlib import Path

from scripts import demo_check


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_demo_assets_exist():
    assert (PROJECT_ROOT / "docs/demo-script.md").exists()
    assert (PROJECT_ROOT / "demo_workspace/calculator.py").exists()
    assert (PROJECT_ROOT / "demo_workspace/tests/test_calculator.py").exists()
    assert (PROJECT_ROOT / "scripts/demo_check.py").exists()


def test_demo_check_success_returns_zero(capsys):
    exit_code = demo_check.main(["--root", str(PROJECT_ROOT)])

    assert exit_code == 0
    assert "PASS demo_check" in capsys.readouterr().out


def test_demo_check_missing_required_file_returns_nonzero(tmp_path, capsys):
    (tmp_path / "README.md").write_text(
        "演示与答辩流程 docs/demo-script.md python main.py "
        "python scripts/demo_check.py python scripts/run_evals.py",
        encoding="utf-8",
    )

    exit_code = demo_check.main(["--root", str(tmp_path)])

    output = capsys.readouterr().out
    assert exit_code == 1
    assert "FAIL demo_check" in output
    assert "docs/demo-script.md" in output


def test_readme_contains_demo_flow_section():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

    assert "演示与答辩流程" in readme
    assert "docs/demo-script.md" in readme
    assert "python scripts/demo_check.py" in readme
    assert "python scripts/run_evals.py" in readme

