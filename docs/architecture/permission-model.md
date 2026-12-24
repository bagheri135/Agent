# Permission Model

**Status:** Implemented for Phase 6 task `p6-permissions`, pending exact-SHA validation and review.
**Scope:** Immutable permission definitions, exact scoped requirements, explicit Agent-bound grants,
declaration metadata, deterministic evaluation, and structured allow/deny decisions. This is an
in-memory model; it is not a persistence or runtime-enforcement gateway.

## Concepts and authority

- **Definition:** names a permission and describes its meaning. A definition grants nothing.
- **Declaration/request:** a Tool or Plugin states the permissions it requires. It is metadata,
  not authorization. A declaration cannot create or widen a grant.
- **Grant:** explicit authorization bound to one Agent, one permission, and one exact scope.
  It records a distinct grantor, source, reason, creation time, and optional expiry. An Agent
  cannot grant permission to itself.
- **Requirement:** one exact permission identifier paired with one exact resource scope.
- **Policy:** an explicit allow-list of defined permission/scope pairs. Missing, malformed, or
  non-allow-listed policy state denies.
- **Effective permission:** the intersection of policy allowance, the Agent's active exact-scope
  grant, and (when supplied) the Tool/Plugin declaration.
- **Decision:** immutable allow/deny result with a stable reason and the failed requirement.

## Scope and expiry

Scope is an exact pair of kind and value. Wildcards and implicit parent/child inheritance are
rejected; one directory, host, tool, or resource identifier does not authorize another. A grant
is valid only for its bound Agent and exact permission/scope pair. Expiry is evaluated against an
injected timezone-aware clock; at the expiry instant the grant is expired. Temporary grants
therefore require an explicit expiry timestamp. Persistent storage and grant lifecycle operations
are deferred.

## Evaluation contract

`evaluate_permissions` checks all requirements and allows only when every requirement has:
1. a known definition;
2. an exact policy allow-list entry;
3. an exact active grant bound to the requested Agent; and
4. an exact declaration entry when a declaration is supplied.

Unknown permissions, missing grants, expired grants, policy denial, missing declarations, and
malformed input fail closed with a structured denial. Evaluation is deterministic for the same
inputs and injected time. It does not mutate grants or policy and does not call Tools.

`evaluate_tool_access` adapts `ToolDescriptor.required_permissions` into declared requirements
using an explicit permission-to-scope mapping. Missing or extra scope mappings deny. It reads only
the descriptor metadata and never accesses or invokes the registered Handler.

## Security boundaries and deferred work

- The Agent is the authorization subject; Plugin identity is attribution only.
- Plugin declarations cannot grant permission or exceed the Agent's grant and policy.
- Workers cannot add, remove, delegate, widen, renew, or approve grants.
- No implicit administrator role, wildcard, inheritance, bypass, self-grant, or default allow exists.
- This module does not implement persistence, grant administration, human approval, audit storage,
  consent UI, a permission catalog beyond supplied definitions, or filesystem/network/secret/process
  enforcement. Those belong to their ordered roadmap tasks.
- No plugin loader, dynamic import, third-party execution, sandbox, API, dependency, or configuration
  expansion is introduced. ADR 0007 remains authoritative: third-party Plugin execution stays
  disabled until enforceable OS-level isolation is implemented and tested.
- Tool Registry access remains limited to trusted core composition/wiring; a `core.*` identifier
  is not proof of handler provenance.
