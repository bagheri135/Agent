# Tool Registry and Core Tool Contract

**Status:** Implemented for Phase 6 task `p6-tools`.  
**Scope:** An in-memory, explicit catalog of versioned trusted core Tools and their declarative security metadata. This is not a permission grant or enforcement implementation.

## Contract

A Tool is a named, versioned capability implemented by trusted core code. Each registration consists of:

- `tool_id`: stable identifier in the `core.*` namespace.
- `version`: positive integer; callers resolve an exact version only.
- `description`: concise human-readable purpose.
- `required_permissions`: non-empty, unique permission identifiers declared by the Tool.
- `operation_class`: one of `automatically_permitted`, `restricted`, or `human_approved`.
- `handler`: trusted core implementation satisfying `validate_input(input_document)` and `execute(input_document)`.

A prohibited operation cannot be registered as an executable Tool. Registration rejects invalid identifiers, unsupported namespaces, missing or duplicate permissions, invalid versions, invalid classifications, duplicate ID/version pairs, and handlers that do not satisfy the contract.

## Registry behavior

`ToolRegistry` is process-local and in-memory:

- `register(descriptor, handler)` adds one immutable Tool version. Replacing a registration requires constructing a new Registry.
- `resolve(tool_id, version)` returns immutable metadata for that exact version. Unknown IDs or versions fail closed.
- `list_tools()` returns an immutable tuple ordered by Tool ID and version.
- No dynamic module loading, entry-point discovery, manifest parsing, persistence, or third-party Plugin registration is implemented.
- The public registry API returns metadata only. It has no invocation method and does not expose executable handlers through lookup.

## Security boundary

A Tool's `required_permissions` and `operation_class` are declarations, not grants or proof of authorization. Registration, lookup, and listing do not authorize an Agent or execute a handler. An empty permission declaration is rejected; unknown tools and versions fail closed.

This task does not implement permission grants, effective-permission evaluation, human approval, audit storage, secret resolution, filesystem/network enforcement, or a sandbox. Those remain in their own ordered Phase 6 tasks. A future invocation gateway must enforce the Agent's effective permissions, operation classification, approval requirements, audit policy, and isolation before it can call a handler.

Only trusted core code in the repository may be registered. Third-party Plugin code remains non-executable until enforceable OS-level isolation is implemented and tested, as required by ADR 0007. A separate process alone is not a sandbox.

## Compatibility and boundaries

- Tool versions are resolved exactly; there is no implicit fallback to another version.
- Permission identifiers are opaque declarations at this stage. Their grant, scope, and evaluation semantics are owned by `p6-permissions`.
- Plugin manifests, plugin lifecycle, extension points, and third-party contributions remain deferred to their approved roadmap tasks and ADR 0004 / Phase 11.
- No database migration, dependency, API endpoint, configuration key, or external execution path is introduced.
