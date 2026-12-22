# Security and Permissions Model

This document defines the security principles, permission categories, plugin security policy,
and human approval rules for Agent.

This is a policy design document. Phase 0 does not implement permissions, authentication,
sandboxing, or audit logging. No such controls exist in the code today.

## Security principles

1. **Least privilege**: an agent, plugin, or worker receives only the permissions it needs for
   its approved work, for only as long as it needs them.
2. **Default deny**: actions are denied unless a policy explicitly allows them. An unknown
   action, permission, or plugin contribution is denied.
3. **Explicit permissions**: every permission is named, declared, granted on purpose, and
   recorded. Implicit or inherited permissions are not allowed except through an explicit,
   visible grant.
4. **Separation of responsibilities**: defining an agent, approving a sensitive action, and
   running a task are separate decisions. A plugin cannot approve its own permissions.
5. **Secure secret management**: secrets are stored outside source code and outside plaintext
   backups. Agents and plugins receive secret references, not raw secret values, until the
   moment of use. Secrets are never written to logs or public issues.
6. **Auditability**: permission grants, sensitive actions, approvals, and denials are recorded
   in an append-only audit history that survives restarts and backup restoration.
7. **Fail-safe error handling**: when a permission check, approval check, or isolation check
   fails or errors, the action does not run. Errors deny; they never allow.
8. **Isolation of untrusted extensions**: third-party plugin code is untrusted until proven
   otherwise. A separate process alone is not a secure sandbox.
9. **Human approval for sensitive actions**: high-impact actions require an explicit human
   decision by default. Silence is not approval.

## Permission model

A permission is a named, scoped authorization to perform an action category on a target
scope. It is a tuple: subject (the Agent), action category, target scope, and grant source
(default policy, user grant, temporary grant). The Agent is the security subject and the
holder of the grant. A Plugin is only attribution for an extension or capability used on
behalf of that Agent; it never independently holds a permission or grant. Effective
permission is the intersection of what the Agent was granted, what the Plugin declares and
what the current policy allows. A subject never has more permission than the narrowest of
those layers.
Definition, grant, and enforcement are separate decisions (see
`docs/architecture/domain-model.md`, `## Permission`). A declaration is a request, a grant is
an explicit decision by an authorized principal, and enforcement is the core check at the
Agent boundary before an operation. A Plugin cannot define, approve, grant, widen, renew, or
waive a permission or an approval. A denied operation does not execute and fails closed.

## Agent permission categories

| Category | Examples | Default |
| --- | --- | --- |
| File access (read) | Read files in an allowed workspace path | Deny |
| Filesystem modification | Create, write, move, rename files | Deny |
| Filesystem deletion | Delete files or directories | Deny; requires approval for destructive cases |
| Network access | Reach a host or service | Deny |
| API access | Call internal or external APIs | Deny |
| Database access | Read or write platform data | Deny |
| Credential access | Use a stored secret reference | Deny |
| External communication | Send email, messages, webhooks, posts | Deny; requires approval |
| Tool execution | Call a tool from the Tool Registry | Deny; explicit per tool |
| Process execution | Start a subprocess or command | Deny |
| Administrative operations | Change agents, permissions, plugins, schedules | Deny; owner only by default |

Rules for all categories:

- Permissions are scoped (for example, a specific directory, host, tool, or secret reference),
  not global.
- Grants have a reason and an owner.
- Temporary grants expire and are recorded in audit history.
- A worker process does not add or remove permissions. It only enforces the permissions of
  the agent and execution it runs.

## Plugin security

### Trust levels

- **Core (trusted)**: code shipped in this repository by the project. Still subject to policy.
- **Verified (reviewed)**: third-party plugin reviewed for a specific version. Review is not a
  proof of safety; it lowers risk only.
- **Unverified (untrusted)**: any third-party plugin without review. Treated as hostile code.

### Permission declarations

- The plugin manifest declares each required permission with a reason and scope. A
  declaration is a request for review, not an accepted permission or a grant.
- Undeclared use of a capability is a policy violation and must fail closed.
- Declared permissions are shown to the user before activation and change.
- A Plugin does not automatically receive the full permissions of the Agent it serves. It
  receives only what the effective intersection allows for the specific operation.
- A Plugin identity, registration, review, installation, or enablement grants no permission
  and does not make the Plugin's code or declarations trusted for authorization decisions.

### Permission review

- Enabling a plugin shows its declared permissions and its dependency list.
- Permission increases require a new explicit user approval.
- An agent cannot enable a plugin or widen its own permissions.
- Registration, installation, or enablement is not proof of trust and is not a permission
  grant. Trust level and permission grant are separate; a verified Plugin still gets only its
  granted, scoped permissions.

### Extension point enforcement

- Every extension invocation is an operation at the Agent boundary. The core enforces
  effective permissions, operation classification, required human approval, and isolation
  for extension use. Consistent with the Agent contract, Disable blocks new Task
  assignments and new Execution starts and does not implicitly cancel existing Executions;
  an existing Execution may continue extension invocations already allowed for it, under
  the official Execution cancellation and fencing rules.
- Enforcement must not rely on a Plugin limiting itself or on its declarations. A Plugin's
  own check is not an enforcement control and is never trusted as one.
- An Extension Point is not a security exception. A Plugin cannot use an Extension Point to
  bypass core permission, approval, audit, isolation, or Worker, Event, and Message controls,
  or to replace or disable them.
- A denied extension invocation executes no Plugin code and has no side effect. Plugin
  output, Events, and Messages are untrusted data; receivers validate them under their own
  contract and permissions.

### Installation verification

- Installation checks the manifest schema, identity, version, and compatibility range.
- Installation records origin and version for audit.
- No integrity check or signature mechanism exists yet; this is deferred.

### Plugin integrity

- The platform records a content hash of installed plugin files at installation time.
- A later change to those files must be detected before activation. The mechanism is planned;
  no implementation exists.

### Compatibility checks

- The contract version range in the manifest must include a supported core contract version.
- Incompatible plugins are refused at installation or activation, not at first call.

### Dependency risks

- Plugin dependencies include other plugins and third-party packages.
- Dependency resolution must be reproducible (locked versions) and visible to the user.
- Known-vulnerable or conflicting dependencies block activation.
- Third-party plugin packages must not be allowed to override or patch core modules.

### Activation and deactivation

- Activation is explicit per plugin and per agent capability.
- Deactivation removes contributed tools from new extension invocations immediately. A
  disabled or uninstalled Plugin cannot be used for a new extension invocation, and an
  existing Execution must not treat a disabled Plugin as permission to start one.
- Deactivation does not implicitly cancel an existing extension invocation or Execution;
  existing work follows the official Execution cancellation and fencing rules.
- Deactivation does not erase audit history.

### Isolation requirements

- Plugins run with no more permissions than the agent whose capability they serve.
- **A separate process alone does not constitute a secure sandbox.** It limits direct memory
  access but does not control filesystem, network, or credential access reliably across
  platforms.
- **Arbitrary third-party plugin execution must not be enabled until enforceable OS-level
  isolation has been implemented and tested.**
- Isolated execution must be enforceable: filesystem boundaries, network boundaries,
  credential boundaries, and resource limits. It must fail closed if isolation cannot be
  established.
- No sandbox technology (Docker, WASM, OS mechanisms, or others) is selected here. Selection
  requires a documented cross-platform technical assessment (see ADR 0007). Until then, only
  core code in this repository may run, and untrusted plugin loading remains disabled.

## Human approval requirements

These operations require explicit human approval by default, even when the agent has the
related permission:

- Destructive file operations: deleting data, overwriting files, mass cleanup.
- Irreversible data modifications: dropping data, schema changes that lose data, deleting
  history.
- Financial or trading transactions: placing orders, moving funds, changing trading settings.
- External messages and publications: email, chat messages, public posts, webhook calls that
  notify other people.
- Credential or permission changes: creating, reading, rotating, or revoking secrets; granting
  or removing permissions; enabling plugins.
- Production deployments: releasing, deploying, or changing production infrastructure.
- Actions with material financial cost: paid API calls, purchases, resource provisioning.
- Operations affecting sensitive information: reading, exporting, or sharing personal or
  private data beyond the approved scope.

An approval request shows: the agent, the exact action, the target, the expected effect, and
the cost or risk. Approval is for one specific action or a clearly scoped time-limited grant,
is recorded in audit history, and cannot be given by the same automated agent that requests
it. By default, lack of response is a denial.

## Operation classes

| Class | Meaning | Examples |
| --- | --- | --- |
| Automatically permitted | Allowed by explicit policy; no approval needed; still audited | Reading allowed workspace files, creating a task, writing execution results |
| Restricted | Allowed only under limits and conditions; may need a grant | Network access to declared hosts, process execution with limits, tool calls within scope |
| Human-approved | Requires an explicit human decision per request or scoped grant | External messages, destructive changes, credential changes, deployments, financial actions |
| Prohibited | Never allowed in the platform, regardless of permission or approval | Embedding secrets in logs or source, bypassing permission checks, self-granting permissions, running untrusted plugin code without isolation |

Prohibited operations cannot be enabled by configuration. Restricted and human-approved
operations fail closed when the policy state is unknown.

## Event and message permissions

- Events and Messages are not security principals. Possessing an Event, Message, or
  correlation identifier grants no permission.
- Publishing an Event requires an explicit permission scoped to the Event type and subject,
  or a platform component acting under configured policy. Subscribing to or reading an Event
  requires an explicit permission scoped to the Event type and allowed subjects. Unknown or
  ungranted types are denied by default.
- The platform validates and assigns Event and Message identity, producer/sender, type, and
  schema version on admission. A sender cannot spoof another producer, forge a core Event
  type from a plugin namespace, or override identity fields through Event metadata.
- Event payloads and Event metadata, and Message payloads, are untrusted data, never
  instructions or permission decisions. Receivers validate them under their own contract and permissions.
- Plugins receive only Events and Messages allowed by their declared permissions and the
  Agent they serve; untrusted plugin isolation rules still apply. Workers receive no
  permission from Event or Message traffic.
- Event payloads and Event metadata, and Message payloads, must never contain secrets, raw
  credential values, or sensitive personal data beyond the minimum. Message has no metadata
  field in this contract. The redaction layer is a safety net, not permission to include such data.
- Events do not replace audit records. Permission changes, approvals, denials, sensitive
  actions, and external Messages remain subject to audit and human approval rules above.

## Relationship to the plugin system

- Plugin contribution of tools never bypasses this model: a tool call still goes through the
  Agent's permissions and the operation classification. This applies to every Extension
  Point, not only tools.
- A plugin that declares fewer permissions never gains more. A plugin that declares more
  cannot use them unless the agent also has them and policy allows.
- A Plugin's code or declarations are not trusted merely because the Plugin is registered,
  reviewed, installed, or enabled. Authorization is enforced by the core, not by the Plugin.
- Extension Points are the only supported extension path and never grant authority or expose
  core internals. Undeclared or out-of-contract contributions fail closed.
- The permission model is not weakened for Workers, Events, or Messages: a Worker never
  grants permission, and an Event or Message never carries or grants permission. A Plugin
  subscription or publication still needs explicit permission and allowed scope.
- Untrusted plugin execution stays disabled until ADR 0007 isolation requirements are met.
- Separate future decisions, not defined or implemented by the Phase 2 concept contract:
  isolation technology and sandbox, verification of installation origin and integrity,
  permission consent user experience, permission catalog and role model, and runtime
  enforcement mechanisms. These are assigned to Phase 6 and Phase 11 (for example
  `p6-permissions`, `p6-sandbox`, `p11-permissions`, `p11-isolation`, `p11-tests`).

## Related documents

- [Domain Model](domain-model.md)
- [Data Retention and Recovery](data-retention-and-recovery.md)
- [ADR 0006: Least-Privilege Security](../decisions/0006-least-privilege-security.md)
- [ADR 0007: Isolation of Untrusted Plugins](../decisions/0007-untrusted-plugin-isolation.md)
- [SECURITY.md](../../SECURITY.md)
