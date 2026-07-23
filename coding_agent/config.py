"""Centralized runtime configuration for codingAgent."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit, urlunsplit

DEFAULT_MODEL_ID = "glm-5.0"
DEFAULT_LLM_TIMEOUT = 60.0
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_LOG_LEVEL = "info"
DEFAULT_DATABASE_URL = (
    "mysql+pymysql://coding_agent:coding_agent_password@127.0.0.1:3306/coding_agent?charset=utf8mb4"
)
DEFAULT_DATABASE_POOL_SIZE = 5
DEFAULT_DATABASE_MAX_OVERFLOW = 10
DEFAULT_DATABASE_POOL_RECYCLE = 1800
DEFAULT_DATABASE_ECHO = False
DEFAULT_DATABASE_CONNECT_TIMEOUT = 5
DEFAULT_CONVERSATION_STORE_BACKEND = "json"
CONVERSATION_STORE_BACKENDS = frozenset({"json", "mysql"})

SECRET_FIELD_NAMES = {"api_key"}


def _env_value(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _cnb_base_url(env: Mapping[str, str]) -> str | None:
    endpoint = _env_value(env, "CNB_API_ENDPOINT")
    repo_slug = _env_value(env, "CNB_REPO_SLUG")
    if endpoint and repo_slug:
        return f"{endpoint.rstrip('/')}/{repo_slug.strip('/')}/-/ai-ide/v2"
    return None


def _float_env(env: Mapping[str, str], name: str, default: float) -> float:
    value = _env_value(env, name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise EnvironmentError(f"{name} must be a number") from exc


def _int_env(env: Mapping[str, str], name: str, default: int) -> int:
    value = _env_value(env, name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise EnvironmentError(f"{name} must be an integer") from exc


def _bool_env(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = _env_value(env, name)
    if value is None:
        return default
    normalized = value.casefold()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise EnvironmentError(f"{name} must be a boolean")


def _conversation_backend_env(env: Mapping[str, str]) -> str:
    value = _env_value(env, "CONVERSATION_STORE_BACKEND") or DEFAULT_CONVERSATION_STORE_BACKEND
    normalized = value.casefold()
    if normalized not in CONVERSATION_STORE_BACKENDS:
        allowed = ", ".join(sorted(CONVERSATION_STORE_BACKENDS))
        raise EnvironmentError(f"CONVERSATION_STORE_BACKEND must be one of: {allowed}")
    return normalized


def redact_url_password(url: str | None) -> str | None:
    """Return a URL with its password replaced by ***."""

    if not url:
        return url
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "<redacted-url>"
    if not parsed.password:
        return url

    username = parsed.username or ""
    hostname = parsed.hostname or ""
    try:
        port = f":{parsed.port}" if parsed.port else ""
    except ValueError:
        return "<redacted-url>"
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    userinfo = f"{username}:***@" if username else "***@"
    safe_netloc = f"{userinfo}{hostname}{port}"
    return urlunsplit(
        (
            parsed.scheme,
            safe_netloc,
            parsed.path,
            parsed.query,
            parsed.fragment,
        )
    )


@dataclass(frozen=True)
class AppConfig:
    api_key: str | None
    base_url: str | None
    model_id: str
    llm_timeout: float
    workspace_root: Path
    data_dir: Path
    host: str
    port: int
    log_level: str
    database_url: str
    database_pool_size: int
    database_max_overflow: int
    database_pool_recycle: int
    database_echo: bool
    database_connect_timeout: int
    conversation_store_backend: str

    def require_base_url(self) -> str:
        if not self.base_url:
            raise EnvironmentError(
                "BASE_URL is missing. Set BASE_URL or CNB_API_ENDPOINT + CNB_REPO_SLUG."
            )
        return self.base_url

    def require_api_key(self) -> str:
        if not self.api_key:
            raise EnvironmentError("API_KEY is missing. Set API_KEY or CNB_TOKEN.")
        return self.api_key

    def redacted(self) -> dict[str, object]:
        payload = asdict(self)
        payload["workspace_root"] = str(self.workspace_root)
        payload["data_dir"] = str(self.data_dir)
        payload["database_url"] = redact_url_password(str(payload.get("database_url") or ""))
        for key in SECRET_FIELD_NAMES:
            if payload.get(key):
                payload[key] = "<redacted>"
        return payload

    def __repr__(self) -> str:
        return f"AppConfig({self.redacted()!r})"


def load_config(
    *,
    env: Mapping[str, str] | None = None,
    workspace_root: str | Path | None = None,
    data_dir: str | Path | None = None,
    host: str | None = None,
    port: int | None = None,
    log_level: str | None = None,
) -> AppConfig:
    source = os.environ if env is None else env
    root = Path(workspace_root or _env_value(source, "WORKSPACE_ROOT") or ".").resolve()
    data = Path(data_dir or _env_value(source, "DATA_DIR") or root / ".web-data").resolve()
    return AppConfig(
        api_key=_env_value(source, "API_KEY") or _env_value(source, "CNB_TOKEN"),
        base_url=_env_value(source, "BASE_URL") or _cnb_base_url(source),
        model_id=_env_value(source, "MODEL_ID") or DEFAULT_MODEL_ID,
        llm_timeout=_float_env(source, "LLM_TIMEOUT", DEFAULT_LLM_TIMEOUT),
        workspace_root=root,
        data_dir=data,
        host=host or _env_value(source, "HOST") or DEFAULT_HOST,
        port=port if port is not None else _int_env(source, "PORT", DEFAULT_PORT),
        log_level=log_level or _env_value(source, "LOG_LEVEL") or DEFAULT_LOG_LEVEL,
        database_url=_env_value(source, "DATABASE_URL") or DEFAULT_DATABASE_URL,
        database_pool_size=_int_env(source, "DATABASE_POOL_SIZE", DEFAULT_DATABASE_POOL_SIZE),
        database_max_overflow=_int_env(
            source, "DATABASE_MAX_OVERFLOW", DEFAULT_DATABASE_MAX_OVERFLOW
        ),
        database_pool_recycle=_int_env(
            source, "DATABASE_POOL_RECYCLE", DEFAULT_DATABASE_POOL_RECYCLE
        ),
        database_echo=_bool_env(source, "DATABASE_ECHO", DEFAULT_DATABASE_ECHO),
        database_connect_timeout=_int_env(
            source, "DATABASE_CONNECT_TIMEOUT", DEFAULT_DATABASE_CONNECT_TIMEOUT
        ),
        conversation_store_backend=_conversation_backend_env(source),
    )
