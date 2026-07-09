from types import SimpleNamespace

import main


def test_main_reports_course_environment_errors(monkeypatch, capsys):
    def fail_to_build(**kwargs):
        raise EnvironmentError("请设置 BASE_URL")

    monkeypatch.setattr(main, "build_agent", fail_to_build)

    main.main(argv=["--cli"])

    assert "配置错误: 请设置 BASE_URL" in capsys.readouterr().out


def test_parse_command_supports_slash_commands_and_old_exit_aliases():
    assert main.parse_command(" /HELP ") == "/help"
    assert main.parse_command("/history") == "/history"
    assert main.parse_command("/trace") == "/trace"
    assert main.parse_command("/report") == "/report"
    assert main.parse_command("/context") == "/context"
    assert main.parse_command("/context-detail") == "/context-detail"
    assert main.parse_command("/changes") == "/changes"
    assert main.parse_command("/rollback") == "/rollback"
    assert main.parse_command("/memory") == "/memory"
    assert main.parse_command("/semantic-memory") == "/semantic-memory"
    assert main.parse_command("/forget-all") == "/forget-all"
    assert main.parse_command("/clear") == "/clear"
    assert main.parse_command("/new") == "/new"
    assert main.parse_command("/exit") == "/exit"
    assert main.parse_command("/quit") == "/quit"
    assert main.parse_command("exit") == "/exit"
    assert main.parse_command("quit") == "/quit"
    assert main.parse_command("普通代码任务") is None


def test_parse_command_preserves_memory_arguments_case_and_spaces():
    assert (
        main.parse_command(" /REMEMBER  Keep MyToken Case  ")
        == "/remember  Keep MyToken Case"
    )
    assert (
        main.parse_command("/SEARCH-MEMORY  Demo Keyword")
        == "/search-memory  Demo Keyword"
    )
    assert (
        main.parse_command("/SEMANTIC-MEMORY  加法函数问题")
        == "/semantic-memory  加法函数问题"
    )
    assert main.split_command("/remember  Keep MyToken Case") == (
        "/remember",
        " Keep MyToken Case",
    )


def test_history_only_shows_short_user_and_assistant_summaries():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "检查\ncalculator.py"},
        SimpleNamespace(content=None, tool_calls=[object()]),
        {"role": "tool", "content": "很长的 pytest 工具输出"},
        {"role": "assistant", "content": "已经完成修复并运行了全部测试"},
    ]

    history = main.format_history(messages, max_chars=12)

    assert "用户: 检查 calcul..." in history
    assert "助手:" in history
    assert "已经完成修复并运行了全部测试" not in history
    assert history.endswith("...")
    assert "pytest" not in history
    assert "system" not in history


def test_empty_history_message():
    assert main.format_history([{"role": "system", "content": "system"}]) == "暂无对话历史。"


def test_cli_approval_accepts_yes_and_displays_plan(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")

    approved = main.cli_approval_callback(
        "write_file",
        {"path": "demo.py", "content": "print('ok')"},
    )

    output = capsys.readouterr().out
    assert approved is True
    assert "write_file" in output
    assert "demo.py" in output
    assert "print('ok')" in output


def test_cli_approval_reprompts_then_accepts_no(monkeypatch, capsys):
    answers = iter(["maybe", "no"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    approved = main.cli_approval_callback(
        "edit_file",
        {"path": "demo.py", "old": "x", "new": "y"},
    )

    assert approved is False
    assert "请输入 yes 或 no" in capsys.readouterr().out


def test_rollback_command_requires_confirmation(monkeypatch, tmp_path, capsys):
    import importlib

    from changes import ChangeTracker

    safety_module = importlib.import_module("coding_tools.safety")
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", tmp_path)
    target = tmp_path / "changed.py"
    target.write_text("before\n", encoding="utf-8")
    tracker = ChangeTracker()
    tracker.begin_task()
    tracker.record_before("changed.py")
    target.write_text("after\n", encoding="utf-8")
    tracker.finish_task()
    session = SimpleNamespace(
        change_tracker=tracker,
        describe_changes=tracker.describe,
        rollback=tracker.rollback,
    )

    declined = main.rollback_with_confirmation(session, confirm=lambda: False)

    assert declined == "已取消回滚，文件未发生变化。"
    assert target.read_text(encoding="utf-8") == "after\n"
    assert "changed.py" in capsys.readouterr().out

    approved = main.rollback_with_confirmation(session, confirm=lambda: True)

    assert "已回滚" in approved
    assert target.read_text(encoding="utf-8") == "before\n"


def test_forget_all_command_requires_confirmation():
    session = SimpleNamespace(
        describe_memories=lambda: "长期记忆：\n1. mem_1: note",
        forget_all_memories=lambda: "cleared",
    )

    assert main.forget_all_with_confirmation(session, confirm=lambda: False) == "已取消清空长期记忆。"
    assert main.forget_all_with_confirmation(session, confirm=lambda: True) == "cleared"


def test_help_text_includes_trace_report_context_and_memory_commands():
    assert "/trace" in main.HELP_TEXT
    assert "/report" in main.HELP_TEXT
    assert "/context" in main.HELP_TEXT
    assert "/context-detail" in main.HELP_TEXT
    assert "/memory" in main.HELP_TEXT
    assert "/remember" in main.HELP_TEXT
    assert "/search-memory" in main.HELP_TEXT
    assert "/semantic-memory" in main.HELP_TEXT
    assert "/forget" in main.HELP_TEXT
    assert "/forget-all" in main.HELP_TEXT
