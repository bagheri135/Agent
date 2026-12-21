# ADR 0004: Plugin-First Extensibility Architecture

- Status: Accepted
- Date: 2026-12-20

## Context

Agent must be extensible without changing the core for every new tool, task type, or model
provider. Extensions come from the project and from third parties.

## Decision

Extensibility goes through plugins. Plugins contribute tools, task types, model providers,
event subscribers, and API extensions through the extension contract. Core code does not
special-case individual plugins. Agents use plugin capabilities through the Tool Registry and
the contract, subject to the permission model.

## Alternatives considered

- Hard-code all integrations in the core.
- Load arbitrary Python modules by path without a manifest.
- Fork-based customization of the core.

## Rationale

A plugin boundary keeps the core small, allows independent releases, and gives one place to
declare permissions, compatibility, and dependencies. Fork-based customization would make
updates and security fixes expensive.

## Consequences

- Every new capability that belongs to an extension must define its contract contribution.
- Permission declarations and compatibility checks are part of plugin loading from the
  start.
- Plugin execution stays subject to ADR 0007 isolation policy.

## Risks

- A weak contract blocks useful extensions. Mitigation: versioned contracts (ADR 0005).
- Plugins could bypass permissions if loading is careless. Mitigation: no direct core access;
  all calls go through the Tool Registry and permission checks.

## Future implications

A plugin manager and manifest format are future work in the approved roadmap. Marketplace
features, if any, are not approved scope in this phase.
