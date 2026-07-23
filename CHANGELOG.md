# Changelog

## 1.15.0-B

- Added selectable conversation persistence with `CONVERSATION_STORE_BACKEND=json|mysql`.
- Added `ConversationRepository` contracts for metadata-only lists and full message loads.
- Added MySQL Conversation/Message repository with row-level locking, revision checks and transactional message sync.
- Added runtime JSON sidecar storage for non-migrated Web state such as Trace, Changes, Skills and Terminal snapshots.
- Added deterministic JSON-to-MySQL migration command: `coding-agent migrate-conversations --from-json`.
- Added tests for revision updates, rollback safety, summary/tool-call round trips, sidecar boundaries and migration conflict handling.
- Kept JSON as the default backend. MySQL mode does not silently fall back to JSON when the database is unavailable.

## 1.15.0-A

- Added MySQL 8 database infrastructure with SQLAlchemy 2.x typed ORM models.
- Added Alembic configuration and initial migration `20260722_1510`.
- Added lazy Engine and Session helpers plus structured database health checks.
- Added Docker Compose for local MySQL development.
- Added unit and MySQL-marked integration tests for configuration, health, schema, constraints, rollback and migrations.
- Updated CI to provision MySQL and run migrations before tests.
- Kept existing JSON Conversation Store as the active business data source.

## 1.14.0

- Unified runtime version in `coding_agent.version`.
- Added centralized runtime configuration in `coding_agent.config`.
- Added production Web mode via `coding-agent web --workspace .`.
- FastAPI can serve the built React app and preserves `/api/*` routing.
- Added Python packaging metadata, console script, Ruff and Mypy configuration.
- Added CI checks for tests, offline evals, compileall, Ruff, Mypy, frontend typecheck and frontend build.
- Added product documentation, security model, contributing guide and license.

## 1.13.0

- Added recoverable multi-conversation Web Workspace.
- Persisted conversation state under `.web-data/conversations/`.
- Restored completed, failed and idle conversations after backend restart.
- Marked running or waiting approval tasks as interrupted after restart.

## 1.12.0

- Added Codex-like Workspace layout, richer inspector panels, Skills and read-only Terminal UX.

## 1.11.0

- Added one-command CNB startup scripts with dynamic preview URL handling.

## 1.10.0

- Added FastAPI + Vite Web UI Lite with polling and approval-preserving writes.
