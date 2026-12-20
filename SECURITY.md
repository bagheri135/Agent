# Security Policy

## Supported versions

Agent is in early development. Security fixes are applied to the latest version on the `main`
branch only.

## Reporting a vulnerability

Do not report security vulnerabilities through public GitHub issues, discussions, or pull
requests.

Instead, use GitHub's private vulnerability reporting on this repository:

1. Open the repository on GitHub.
2. Go to the **Security** tab.
3. Select **Report a vulnerability**.

Please include:

- A description of the issue and its impact.
- Steps to reproduce it.
- The version or commit where you observed it.
- Any suggested fix, if you have one.

You can expect an initial response within a reasonable time. Please give the maintainers a
chance to fix the issue before you disclose it publicly.

## Scope

This policy covers the code and configuration in this repository. It does not cover third-party
dependencies. Report issues in third-party dependencies to their own maintainers.

## Handling secrets

- Never commit secrets, tokens, or real `.env` files.
- Use `.env.example` to document configuration variables.
- Use `AGENT_*` environment variables for local configuration.
