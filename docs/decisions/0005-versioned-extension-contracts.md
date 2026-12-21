# ADR 0005: Versioned, Stable Extension Contracts

- Status: Accepted (contract format and version scheme deferred)
- Date: 2026-12-20

## Context

Plugins depend on interfaces provided by the core. If those interfaces change without notice,
installed plugins break. If they never change, the core cannot improve.

## Decision

Divide core extension interfaces into explicit contracts with version numbers. Plugins
declare a supported contract version range in their manifest. The core loads a plugin only
when the range includes a supported contract version. Breaking changes require a new contract
version; old versions stay supported for a documented window.

## Alternatives considered

- No versioning; plugins track the latest core.
- One global platform version only.
- Freeze interfaces permanently.

## Rationale

Contract versions separate "the core changed" from "the plugin interface broke". They let
the core evolve while keeping working plugins working.

## Deferred technical selections

- Contract encoding and format (for example Python entry points, typed interfaces, or
  protocol objects).
- Version numbering scheme details and deprecation window length.
- Whether contracts are grouped per contribution type.

These are proposed for the plugin phase and must not be treated as accepted here.

## Consequences

- Contract changes need review and documentation.
- Manifest compatibility checks are required at install and activation.

## Risks

- Too many contract versions create maintenance cost. Mitigation: keep the number of
  supported versions small and state the window.
- A too-thin contract forces plugins to bypass it. Mitigation: review with real plugin needs.

## Future implications

The specific contract design is decided in the phase that implements the plugin system, with
an ADR.
