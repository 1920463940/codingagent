from types import SimpleNamespace

import main


def test_main_reports_course_environment_errors(monkeypatch, capsys):
    def fail_to_build(**kwargs):
        raise EnvironmentError("请设置 BASE_URL")

    monkeypatch.setattr(main, "build_agent", fail_to_build)

    main.main()

    assert "配置错误: 请设置 BASE_URL" in capsys.readouterr().out


def test_parse_command_supports_slash_commands_and_old_exit_aliases():
    assert main.parse_command(" /HELP ") == "/help"
    assert main.parse_command("/history") == "/history"
    assert main.parse_command("/clear") == "/clear"
    assert main.parse_command("/new") == "/new"
    assert main.parse_command("/exit") == "/exit"
    assert main.parse_command("/quit") == "/quit"
    assert main.parse_command("exit") == "/exit"
    assert main.parse_command("quit") == "/quit"
    assert main.parse_command("普通代码任务") is None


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
