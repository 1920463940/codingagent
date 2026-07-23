import importlib.metadata
from pathlib import Path

import pytest

from coding_agent.config import (
    DEFAULT_DATABASE_CONNECT_TIMEOUT,
    DEFAULT_DATABASE_MAX_OVERFLOW,
    DEFAULT_DATABASE_POOL_RECYCLE,
    DEFAULT_DATABASE_POOL_SIZE,
    DEFAULT_DATABASE_URL,
    DEFAULT_HOST,
    DEFAULT_PORT,
    load_config,
)
from coding_agent.version import VERSION, api_version
import main


ENV_NAMES = (
    "API_KEY",
    "BASE_URL",
    "MODEL_ID",
    "LLM_TIMEOUT",
    "WORKSPACE_ROOT",
    "DATA_DIR",
    "HOST",
    "PORT",
    "LOG_LEVEL",
    "DATABASE_URL",
    "DATABASE_POOL_SIZE",
    "DATABASE_MAX_OVERFLOW",
    "DATABASE_POOL_RECYCLE",
    "DATABASE_ECHO",
    "DATABASE_CONNECT_TIMEOUT",
    "CONVERSATION_STORE_BACKEND",
    "CNB_API_ENDPOINT",
    "CNB_REPO_SLUG",
    "CNB_TOKEN",
)


def clear_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_single_runtime_version_source():
    assert VERSION == "1.15.0"
    assert api_version() == f"V{VERSION}"


def test_config_defaults(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    config = load_config(workspace_root=tmp_path)

    assert config.api_key is None
    assert config.base_url is None
    assert config.model_id == "glm-5.0"
    assert config.llm_timeout == 60.0
    assert config.workspace_root == tmp_path.resolve()
    assert config.data_dir == (tmp_path / ".web-data").resolve()
    assert config.host == DEFAULT_HOST == "127.0.0.1"
    assert config.port == DEFAULT_PORT == 8000
    assert config.log_level == "info"
    assert config.database_url == DEFAULT_DATABASE_URL
    assert config.database_pool_size == DEFAULT_DATABASE_POOL_SIZE
    assert config.database_max_overflow == DEFAULT_DATABASE_MAX_OVERFLOW
    assert config.database_pool_recycle == DEFAULT_DATABASE_POOL_RECYCLE
    assert config.database_echo is False
    assert config.database_connect_timeout == DEFAULT_DATABASE_CONNECT_TIMEOUT
    assert config.conversation_store_backend == "json"


def test_config_env_overrides_and_cnb_fallback(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setenv("CNB_API_ENDPOINT", "https://cnb.example/")
    monkeypatch.setenv("CNB_REPO_SLUG", "owner/repo")
    monkeypatch.setenv("CNB_TOKEN", "cnb-secret")
    monkeypatch.setenv("MODEL_ID", "custom-model")
    monkeypatch.setenv("LLM_TIMEOUT", "12.5")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv(
        "DATABASE_URL",
        "mysql+pymysql://user:db-secret@127.0.0.1:3307/custom?charset=utf8mb4",
    )
    monkeypatch.setenv("DATABASE_POOL_SIZE", "7")
    monkeypatch.setenv("DATABASE_MAX_OVERFLOW", "3")
    monkeypatch.setenv("DATABASE_POOL_RECYCLE", "900")
    monkeypatch.setenv("DATABASE_ECHO", "true")
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT", "8")
    monkeypatch.setenv("CONVERSATION_STORE_BACKEND", "mysql")

    config = load_config(workspace_root=tmp_path)

    assert config.base_url == "https://cnb.example/owner/repo/-/ai-ide/v2"
    assert config.api_key == "cnb-secret"
    assert config.model_id == "custom-model"
    assert config.llm_timeout == 12.5
    assert config.data_dir == (tmp_path / "data").resolve()
    assert config.host == "0.0.0.0"
    assert config.port == 9000
    assert config.log_level == "debug"
    assert config.database_url.endswith("@127.0.0.1:3307/custom?charset=utf8mb4")
    assert config.database_pool_size == 7
    assert config.database_max_overflow == 3
    assert config.database_pool_recycle == 900
    assert config.database_echo is True
    assert config.database_connect_timeout == 8
    assert config.conversation_store_backend == "mysql"

    monkeypatch.setenv("BASE_URL", "https://local.example/v1")
    monkeypatch.setenv("API_KEY", "local-secret")
    local = load_config(workspace_root=tmp_path)
    assert local.base_url == "https://local.example/v1"
    assert local.api_key == "local-secret"


def test_sensitive_config_is_redacted(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setenv("API_KEY", "do-not-serialize")
    monkeypatch.setenv(
        "DATABASE_URL",
        "mysql+pymysql://db-user:database-secret@127.0.0.1:3306/coding_agent",
    )
    config = load_config(workspace_root=tmp_path)

    redacted = config.redacted()
    assert redacted["api_key"] == "<redacted>"
    assert redacted["database_url"] == "mysql+pymysql://db-user:***@127.0.0.1:3306/coding_agent"
    assert "do-not-serialize" not in repr(config)
    assert "database-secret" not in repr(config)
    assert "do-not-serialize" not in str(redacted)
    assert "database-secret" not in str(redacted)


def test_config_rejects_invalid_conversation_backend(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setenv("CONVERSATION_STORE_BACKEND", "sqlite")

    with pytest.raises(EnvironmentError):
        load_config(workspace_root=tmp_path)


def test_console_parser_supports_new_modes_and_legacy_flags():
    parser = main.build_parser()

    assert parser.parse_args(["cli"]).mode == "cli"
    solo = parser.parse_args(["solo", "fix tests"])
    assert solo.mode == "solo"
    assert solo.task == "fix tests"
    web = parser.parse_args(["web", "--workspace", ".", "--host", "127.0.0.1", "--port", "8123"])
    assert web.mode == "web"
    assert web.workspace == "."
    assert web.host == "127.0.0.1"
    assert web.port == 8123
    migrate = parser.parse_args(
        ["migrate-conversations", "--from-json", "--dry-run", "--data-dir", ".web-data"]
    )
    assert migrate.mode == "migrate-conversations"
    assert migrate.from_json is True
    assert migrate.dry_run is True
    assert migrate.data_dir == ".web-data"
    assert parser.parse_args(["--cli"]).cli is True
    assert parser.parse_args(["--solo", "task"]).solo == "task"
    assert parser.parse_args(["--web", "--port", "8123"]).web is True


def test_main_py_legacy_entrypoint_still_dispatches(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "run_cli", lambda: calls.append(("cli", None)))
    monkeypatch.setattr(main, "run_solo", lambda task: calls.append(("solo", task)) or 0)
    monkeypatch.setattr(main, "run_web", lambda **kwargs: calls.append(("web", kwargs)))

    assert main.main(["--cli"]) == 0
    assert main.main(["--solo", "legacy task"]) == 0
    assert main.main(["--web", "--port", "8123"]) == 0

    assert calls == [
        ("cli", None),
        ("solo", "legacy task"),
        ("web", {"port": 8123}),
    ]


def test_project_metadata_version_is_dynamic_when_installed():
    try:
        metadata_version = importlib.metadata.version("mini-coding-agent")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("project is not installed in editable/package mode")
    assert metadata_version == VERSION
