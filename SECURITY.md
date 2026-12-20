# Security Policy

## Supported versions

Agent is in early development. Security fixes are applied to the latest version on the `main`
branch only.

## Reporting a vulnerability

Do not post security vulnerability details in public GitHub issues, discussions, or pull
requests.

### Reporting channel

GitHub **Private Vulnerability Reporting** is **enabled** on this repository (verified on
2026-12-20).

1. Open the repository **Security** tab:
   https://github.com/bagheri135/Agent/security
2. Select **Report a vulnerability**.
3. Submit the report through the private advisory form.

This channel is private: only the maintainers can see the report. Do not open a public issue
with vulnerability details.

Please include in your private report:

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
