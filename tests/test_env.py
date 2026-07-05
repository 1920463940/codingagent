from types import SimpleNamespace

import pytest

import _env


ENV_NAMES = (
    "API_KEY",
    "BASE_URL",
    "MODEL_ID",
    "CNB_API_ENDPOINT",
    "CNB_REPO_SLUG",
    "CNB_TOKEN",
)


def clear_course_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_local_configuration_has_priority(monkeypatch):
    clear_course_env(monkeypatch)
    monkeypatch.setenv("BASE_URL", "https://local.example/v1")
    monkeypatch.setenv("API_KEY", "local-key")
    monkeypatch.setenv("CNB_API_ENDPOINT", "https://cnb.example")
    monkeypatch.setenv("CNB_REPO_SLUG", "owner/repo")
    monkeypatch.setenv("CNB_TOKEN", "cnb-key")

    assert _env.get_base_url() == "https://local.example/v1"
    assert _env.get_api_key() == "local-key"


def test_cnb_configuration_is_used_as_fallback(monkeypatch):
    clear_course_env(monkeypatch)
    monkeypatch.setenv("CNB_API_ENDPOINT", "https://cnb.example")
    monkeypatch.setenv("CNB_REPO_SLUG", "owner/repo")
    monkeypatch.setenv("CNB_TOKEN", "cnb-key")

    assert _env.get_base_url() == "https://cnb.example/owner/repo/-/ai-ide/v2"
    assert _env.get_api_key() == "cnb-key"


def test_model_override_and_default(monkeypatch):
    clear_course_env(monkeypatch)
    assert _env.get_model_id() == "glm-5.0"
    monkeypatch.setenv("MODEL_ID", "course-model")
    assert _env.get_model_id() == "course-model"


def test_missing_configuration_has_clear_errors(monkeypatch):
    clear_course_env(monkeypatch)
    with pytest.raises(EnvironmentError, match="BASE_URL"):
        _env.get_base_url()
    with pytest.raises(EnvironmentError, match="API_KEY"):
        _env.get_api_key()


def test_collect_stream_builds_content_and_tool_calls():
    chunks = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content="你",
                        tool_calls=None,
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content="好",
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="call-1",
                                function=SimpleNamespace(
                                    name="read_file",
                                    arguments='{"path":',
                                ),
                            )
                        ],
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id=None,
                                function=SimpleNamespace(
                                    name=None,
                                    arguments='"a.py"}',
                                ),
                            )
                        ],
                    )
                )
            ]
        ),
    ]

    message = _env._collect_stream(chunks)

    assert message.content == "你好"
    assert message.tool_calls[0].id == "call-1"
    assert message.tool_calls[0].function.name == "read_file"
    assert message.tool_calls[0].function.arguments == '{"path":"a.py"}'
