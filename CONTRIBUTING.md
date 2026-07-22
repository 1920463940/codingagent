# Contributing

## Development Setup

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd web/frontend
npm ci
```

On Windows, use the matching `.venv\Scripts\python.exe` path.

## Checks

Run before opening a pull request:

```bash
python -m pytest tests -v
python scripts/run_evals.py
python -m compileall -q .
ruff check .
ruff format --check .
mypy coding_agent web/backend main.py _env.py
cd web/frontend
npm run typecheck
npm run build
```

## Contribution Rules

- Keep CLI and Web compatibility unless a change explicitly migrates both.
- Do not add real API-key requirements to tests or CI.
- Do not commit `.web-data/`, `.memory/`, `.run/`, `.tools/`, `.venv/`, frontend `node_modules/` or `dist/`.
- Do not add login, multi-user state, SSE/WebSocket, SQLite or sandbox changes without a dedicated design task.
