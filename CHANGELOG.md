# Changelog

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
