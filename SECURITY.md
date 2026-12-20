# Security Policy

## Supported versions

Agent is in early development. Security fixes are applied to the latest version on the `main`
branch only.

## Reporting a vulnerability

Do not post security vulnerability details in public GitHub issues, discussions, or pull
requests.

### Current reporting channel

GitHub private vulnerability reporting is **not enabled** on this repository at this time.
The maintainers plan to enable it. Until then:

1. Open a public GitHub issue with the title `Security contact request`.
2. Do not include any vulnerability details, reproduction steps, logs, or affected version
   information in that issue.
3. In the issue, ask the maintainers to provide a private channel for a security report.
4. Send the full report through the private channel the maintainers give you.

If private vulnerability reporting has been enabled by the time you read this, you can instead:

1. Open the repository on GitHub.
2. Go to the **Security** tab.
3. Select **Report a vulnerability** and send the details there.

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
