# Human Approval for Sensitive Operations

**Status:** Implemented for Phase 6 task `p6-approval`.
**Scope:** An in-memory, fail-closed approval gate for operations classified as restricted or
human-approved. It records approval requests, records decisions made by a distinct human
principal, and authorizes one exact operation while a matching, unexpired, single-use approval
exists. It is not a persistence layer, notification channel, UI, audit log, permission evaluator,
or Tool invocation gateway.

## Concepts and authority

- **Approval request:** a request for human approval of one exact operation. It binds the
  requesting Agent, Tool ID, Tool version, operation class, exact permission requirements, a
  SHA-256 digest of the canonical action input, a human-readable summary, the request time and
  an expiry time. Only `restricted` and `human_approved` operations may be requested.
- **Approval decision:** a human principal's final approve or deny decision on one pending
  request, with the approver identifier, decision time and reason. The approver must be a
  distinct principal: an Agent cannot approve its own operation.
- **Approval policy:** declares which operation classes require human approval (by default only
  `human_approved`) and the maximum approval lifetime in seconds.
- **Approval record:** immutable snapshot of a request with its current status (`pending`,
  `approved`, `denied`, `expired`, `consumed`, `revoked`), decision and consumption time.
- **Approval outcome:** fail-closed authorization result with a stable reason and, when allowed
  by an approval, the consumed approval identifier.

## Action binding

An approval authorizes exactly one operation, not a class of operations. Authorization requires
an exact match on Agent, Tool ID, Tool version, operation class, the full set of permission
requirements, and the action digest. The digest is computed over a canonical JSON representation
(`sort_keys`, compact separators, no NaN/Infinity) of the action input; inputs that cannot be
represented as canonical JSON are rejected rather than approximated. Changing any input byte,
scope, Tool version or Agent therefore requires a new approval.

## Lifecycle and evaluation contract

1. `ApprovalGate.request` records a pending request. Identifiers are never reused, and a request
   whose lifetime exceeds the policy maximum is rejected.
2. `ApprovalGate.decide` records a decision on a pending, unexpired request. A decision cannot
   precede the request, cannot be made by the requesting Agent, and is final: a decided, expired,
   revoked or consumed request cannot be decided again. A decision at or after the expiry instant
   marks the request expired and is rejected.
3. `ApprovalGate.revoke` revokes a pending or approved request. Revocation is final.
4. `ApprovalGate.authorize` evaluates one operation attempt against the injected timezone-aware
   clock:
   - `prohibited` operations are always denied, regardless of policy or approvals;
   - operations whose class is not in the policy's approval-required classes are allowed as
     `not_required` (permission evaluation remains a separate boundary);
   - otherwise the earliest matching approved, unexpired, effective approval is consumed
     atomically and the operation is allowed as `approved`;
   - no match denies as `approval_missing`; a pending, denied, revoked, expired or consumed
     match denies with its own stable reason;
   - malformed input denies as `invalid_request` and never raises.

Authorization is single-use: a successful authorization marks the approval `consumed`, so a
replay of the same operation is denied as `approval_consumed`. Concurrent authorization attempts
are serialized by a lock, so exactly one attempt can consume an approval.

## Security boundaries and deferred work

- The gate is in-memory only. Approvals do not survive process restart and are not shared between
  processes; persistence, delivery of approval requests to a human, a consent UI, and audit
  storage belong to their own roadmap tasks.
- The gate does not evaluate permissions, resolve Tools, validate Tool input, or execute Tools.
  A future invocation gateway must combine permission evaluation, approval authorization and
  audit logging before any Handler runs.
- No implicit approval, default allow, wildcard, delegation, self-approval, or approval reuse
  exists. Missing, expired, revoked, consumed or mismatched approvals deny.
- Workers cannot approve operations; only a distinct human principal identifier can decide.
- No dependency, configuration, API, database, or plugin-loading change is introduced.
