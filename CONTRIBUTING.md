# Contributing to Agent

Thank you for contributing! This project follows a local-first, security-by-default architecture.

## Workflow
1. Branch from the latest active base branch using `feature/<scope>` or `fix/<scope>`.
2. Keep changes focused, typed (`from __future__ import annotations`), and Ruff-clean (max line length 100).
3. Add or update pytest coverage for every behavior change.
4. Run checks before opening a PR:
   ```powershell
   uv run ruff check src tests
   uv run pytest
   ```
5. Never commit secrets, tokens, `.env` files, or local runtime databases.

## Security & Redaction
- Route all external error strings, logs, and audit payloads through `agent.secrets.redact`.
- Enforce explicit consent for new plugin permissions via `PermissionBroker`.
