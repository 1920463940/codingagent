# Security Model

## Scope

codingAgent is designed for local single-user development. It is not a public multi-user SaaS and does not provide account isolation, tenant isolation or an OS sandbox.

## Trust Boundaries

- User browser to FastAPI: local or CNB workspace preview.
- FastAPI to Agent core: trusted in-process calls.
- Agent tools to repository files: constrained by workspace path checks.
- Agent to LLM provider: configured by local or CNB environment variables.

## Write Safety

The Web UI never directly invokes write tools. `write_file`, `edit_file` and `apply_patch` require the Agent approval callback. When approval is pending, the task state becomes `waiting_approval`; the matching conversation id must approve before the tool executes.

## Path Safety

Coding tools resolve paths relative to the repository workspace and reject:

- absolute paths
- parent-directory escapes
- symlink escapes
- sensitive directories such as `.git`, `.venv`, `.env`, `__pycache__` and `.pytest_cache`

## Command Safety

The existing `bash` tool is intentionally narrow and test-oriented. The Web Terminal is read-only and displays tool output summaries; it is not a general interactive shell.

## Secret Handling

The project redacts common sensitive values before persistence:

- API keys and CNB tokens
- Authorization headers
- Cookies
- environment variables with token, secret, password or key-like names

Secrets must not be included in Trace, Report, persisted conversation JSON or API responses.

## Database Security

V1.15.0-A uses MySQL only as local infrastructure. Database credentials are read from environment variables and database URLs are redacted before display. `/api/health` returns structured status and error codes, not full connection URLs or stack traces.

The Docker Compose MySQL service binds to `127.0.0.1:3306` for local development. Do not expose that port directly to the public internet. Schema changes are applied manually with Alembic; application startup does not automatically create tables or modify production databases.

## Known Non-Goals For V1.15.0-A

- SSE or WebSocket streaming
- login or multi-user authorization
- JSON conversation migration to MySQL
- Docker or OS sandbox
- hosted SaaS deployment model
