# ADR 0006: Least-Privilege Security

- Status: Accepted (enforcement deferred)
- Date: 2026-12-20

## Context

Agents and plugins can read files, use the network, run processes, and act on external
systems. Unlimited access would make mistakes and malicious extensions far more damaging.

## Decision

Adopt least privilege and default deny as the base of the security model:

- Every permission is explicit, named, scoped, and auditable.
- Actions are denied unless a policy allows them; failures deny.
- Effective permission is the intersection of agent grants, plugin declarations, and policy.
- Sensitive actions require explicit human approval.
- Secrets are referenced, not embedded, and never logged.

Details are in `docs/architecture/security-model.md`.

## Alternatives considered

- Full local trust: everything running on the machine gets full access.
- Coarse allow-all with a short deny list.

## Rationale

Local-first does not mean single-trust. Agents make automated decisions and plugins come from
third parties. Explicit scoped permissions limit blast radius and create an audit trail.

## Consequences

- Permission checks become part of tool, process, file, network, and admin paths.
- Users must approve grants; defaults deny until configured.
- Audit history for grants and sensitive actions is required in the persistence phase.

## Risks

- Overly strict defaults may frustrate users. Mitigation: clear permission prompts with
  reasons and scoped grants.
- Enforcement gaps if some code path skips checks. Mitigation: central check point and tests
  that assert deny by default.

## Future implications

Enforcement code and audit storage are implemented in later roadmap phases. This ADR sets the
policy they must satisfy.
