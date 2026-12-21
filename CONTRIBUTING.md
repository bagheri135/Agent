# Contributing to Agent

Thank you for your interest in Agent. This guide explains how to set up the project and submit
changes.

## Ground rules

- Be respectful. Follow the [Code of Conduct](CODE_OF_CONDUCT.md).
- Keep changes small and focused. One pull request should solve one problem.
- Write tests for behavior changes.
- Do not include secrets, credentials, or personal environment details in code, tests, issues,
  or pull requests.
- Do not add a dependency unless it is needed. Check its license and confirm it is compatible
  with Apache License 2.0.

## Development setup

1. Install Python 3.12 and [uv](https://docs.astral.sh/uv/).
2. Clone your fork and enter the directory.
3. Install dependencies:

   ```bash
   uv sync
   ```

## Before you open a pull request

Run all checks locally:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Fix all failures before you push.

## Pull request process

1. Create a branch from `main` with a descriptive name, for example
   `feature/add-scheduler` or `fix/health-endpoint`.
2. Make your changes and commit them with clear messages.
3. Push the branch and open a pull request against `main`.
4. Describe what changed, why it changed, and how you tested it.
5. Wait for review. Do not merge your own pull request.

## Commit messages

Use short imperative messages, for example:

```text
Add scheduler component for recurring tasks
Fix health response when settings are overridden
```

## Architecture changes

Significant design decisions are recorded in `docs/decisions/` as architecture decision
records (ADRs). If your change affects architecture, add or update an ADR.
