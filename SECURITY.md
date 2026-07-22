# Security Policy

## Supported Version

Security fixes target the current main branch and the latest tagged release.

## Reporting

Please report security issues privately to the repository maintainers. Include:

- affected version or commit
- reproduction steps
- expected impact
- whether secrets, files or command execution are involved

Do not include real API keys or tokens in reports.

## Current Security Boundaries

- codingAgent is a local single-user tool, not a hosted multi-user service.
- There is no operating-system-level sandbox.
- File tools are constrained to the repository workspace and block sensitive paths such as `.git`, `.env`, `.venv`, caches and parent-directory escapes.
- Web writes require Agent approval callback confirmation.
- Terminal output in the Web UI is read-only and summarizes tool output; it is not an arbitrary shell prompt.
- Secrets such as `API_KEY`, `CNB_TOKEN`, `Authorization` and `Cookie` are redacted before conversation persistence.

See `docs/security-model.md` for details.
