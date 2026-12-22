# ADR 0007: Isolation of Untrusted Plugins

- Status: Accepted (sandbox technology deferred)
- Date: 2026-12-20

## Context

Plugins are independently installable packages, often from third parties. They run code.
Least-privilege permissions help only if the runtime can enforce them. On a single local
machine, plugin code in the same Python process can read files, network, environment
variables, and memory without any enforcement.

## Decision

1. Third-party plugins are untrusted by default.
2. **A separate process alone does not constitute a secure sandbox.** Process separation
   alone does not enforce filesystem, network, credential, or resource boundaries reliably
   across platforms.
3. **Arbitrary third-party plugin execution must not be enabled until enforceable OS-level
   isolation has been implemented and tested.**
4. Isolation must enforce filesystem boundaries, network boundaries, credential boundaries,
   and resource limits, and must fail closed when isolation cannot be established.
5. No sandbox technology is selected in this ADR. Selection requires a documented
   cross-platform technical assessment that compares options (for example OS-level
   confinement mechanisms, containers, or WebAssembly runtimes) against requirements on
   Windows and Linux, including Ubuntu.
6. Until that assessment and its implementation exist, only trusted core code in this
   repository may run. The plugin system may load metadata and manifests, but must not execute
   untrusted third-party code.

## Alternatives considered

- Run third-party plugins in the same process with permission checks in Python.
- Run third-party plugins in a separate process only.
- Select Docker, WASM, or an OS mechanism now without assessment.

The first two are rejected as insecure. The third is rejected because no documented
cross-platform assessment exists yet.

## Rationale

Python-level checks can be bypassed by code inside the same interpreter. A separate process
isolates crash and memory but still shares the user's filesystem, network, and credentials.
Choosing a sandbox technology without assessment risks picking an option that is weak on
Windows or too heavy for a local-first tool.

## Consequences

- The plugin roadmap phase must include isolation assessment, implementation, and tests
  before enabling third-party execution.
- Plugin loading and metadata handling can proceed earlier because it does not execute
  untrusted code.
- Failure to establish isolation blocks plugin execution instead of falling back to
  in-process execution.

## Risks

- Slower plugin ecosystem growth. This is accepted in exchange for safety.
- Sandbox performance or platform gaps. Mitigation: the assessment must cover both Windows
  and Ubuntu and record limits.

## Future implications

A later ADR will record the selected isolation technology and its threat model, after the
assessment. `docs/architecture/security-model.md` and the plugin phase acceptance criteria
must enforce this gate.
