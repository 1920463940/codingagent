import main


def test_main_reports_course_environment_errors(monkeypatch, capsys):
    def fail_to_build():
        raise EnvironmentError("请设置 BASE_URL")

    monkeypatch.setattr(main, "build_agent", fail_to_build)

    main.main()

    assert "配置错误: 请设置 BASE_URL" in capsys.readouterr().out
