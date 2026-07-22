# Architecture

## Overview

codingAgent has three user-facing modes:

- Rich CLI: interactive local conversation with slash commands.
- Solo: one-shot task execution.
- Web Workspace: FastAPI backend plus React frontend.

All modes reuse the same Agent core:

- `agent.py`: tool-calling loop and approval checks.
- `session.py`: multi-turn `AgentSession`, state export and restore.
- `tools.py` and `coding_tools/`: registered coding tools.
- `context.py`: context inspection and compression.
- `memory.py`: optional long-term memory store.
- `trace.py` and `changes.py`: trace/report/change tracking.

## Web Backend

`web/backend/app.py` creates the FastAPI app. API routes use `WebSessionAdapter`, which delegates to `ConversationManager`.

`ConversationManager` owns one independent `AgentSession` per conversation id while enforcing one global running task. Conversation records are persisted by `ConversationStore` under `.web-data/conversations/<uuid>.json`.

On backend startup:

- completed, failed and idle conversations load normally;
- running and waiting approval conversations become interrupted;
- pending approvals, threads and events are not restored.

## Frontend

`web/frontend` is a Vite + React + TypeScript app. It uses relative `/api/...` requests only. In development, Vite proxies `/api` to `http://127.0.0.1:8000`. In production, FastAPI serves the built `dist` directory and handles SPA fallback for non-API routes.

## Configuration

`coding_agent.config.AppConfig` is the central configuration object. It reads local `BASE_URL` + `API_KEY` first and falls back to CNB model variables. Runtime defaults use `127.0.0.1:8000`.

## Versioning

Runtime version comes from `coding_agent.version.VERSION`. FastAPI health and package metadata use that source.
