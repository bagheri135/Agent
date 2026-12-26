# Network Access Policy Gateway

**Status:** Accepted and merged for Phase 6 task `p6-network` (PR #46; validated head `fc606d213597ba8297bfa5d9e867dcc2a38f199b`; merge commit `8c3b1fc07cd4c3d07ba663b770c71cc867e8ddd4`).
**Scope:** A fail-closed, application-level authorization and destination-validation boundary for
exact outbound HTTPS destinations. It validates an Agent's authorization and an exact destination
against an explicit allowlist, resolves DNS only after authorization succeeds, rejects unsafe or
mixed DNS answers, and returns an immutable authorization artifact that pins the validated IP
addresses. It is not an OS-level firewall, network namespace, proxy, sandbox, or HTTP client; that
belongs to `p6-sandbox` and later transport work.

## Purpose and threat model

The gateway protects the trusted core from being tricked into authorizing an outbound connection
to an unintended destination. It addresses:

- unauthorized Agents attempting to reach a destination without an exact, Agent-bound grant;
- destination confusion through malformed, ambiguous, or non-canonical URLs and hostnames;
- allowlist bypass through wildcards, parent-domain or subdomain inheritance, implicit port
  grants, or userinfo/backslash/fragment tricks;
- SSRF through private, loopback, link-local, multicast, unspecified, reserved, or otherwise
  non-global addresses, including mixed DNS answers and IPv4-mapped IPv6 addresses;
- DNS rebinding by pinning the exact validated IP addresses in the authorization result so a
  future transport does not resolve the hostname again.

The gateway is a trusted-core authorization component. It does not claim that Python-level URL
validation is an OS-level egress boundary, and it does not prevent arbitrary network access from
other code running in the same process.

## Exact allowlist semantics

`NetworkDestination` in `src/agent/network.py` is an immutable, validated configuration value with
exactly three fields:

- `scheme`: only `https` is supported (canonicalized to lowercase `https`);
- `hostname`: canonical lowercase IDNA ASCII hostname;
- `port`: integer TCP port `1`–`65535`; default `443`; booleans are rejected.

A destination represents one exact `(scheme, hostname, port)` tuple. There is no wildcard,
domain pattern, CIDR, subdomain inheritance, parent-domain matching, or implicit port matching.
Equality, hashing, and duplicate detection operate on canonical values, so
`API.Example.COM.` and `api.example.com` are the same destination and duplicates are rejected at
gateway construction.

`NetworkGateway(destinations, *, policy, grants=(), resolver=None, clock=None)` validates and
freezes its configuration. It rejects an empty destination collection, malformed entries,
duplicate canonical destinations, a missing or malformed policy, malformed grant collections,
non-callable resolver or clock injections, and destinations whose canonical origin would exceed
the Permission Model's 255-character scope value limit. Malformed security configuration is never
silently repaired.

## Permission identifier and scope format

The gateway reuses the existing Permission Model in `src/agent/permissions.py` without modifying
it. `evaluate_permissions` remains the single authoritative authorization evaluator.

- Permission identifier: `network.connect`
- Scope kind: `network_destination`
- Scope value: the exact canonical destination origin, formatted as
  `https://api.example.com:443` (the port is always present, including the default `443`).

For each request the gateway parses and canonicalizes the URL, identifies its exact destination
tuple, requires an exact match in the configured allowlist, constructs one exact
`PermissionRequirement`, and calls `evaluate_permissions` with the injected timezone-aware clock.
Only after that decision allows does DNS resolution happen. Missing grants, expired grants,
grants not yet active, grants bound to another Agent, grants for another permission, grants with
another scope kind or value, policy denial, a missing permission definition, a naive or invalid
clock result, a clock failure, an evaluator exception, or any unexpected evaluator result all
deny with `NetworkAuthorizationError`. Any unexpected exception during authorization fails
closed.

## Agent-bound authorization

Every grant is bound to one Agent identity and one exact destination origin. A grant for one
Agent never authorizes another Agent, and a grant for one destination never authorizes another
destination, port, or scheme. The gateway does not create, modify, persist, or cache grants.

## URL canonicalization rules

`authorize_url(agent_id, url)` accepts only valid HTTPS URLs and rejects:

- `http` and every other unsupported scheme;
- missing hostnames, IP-literal URLs (IPv4, IPv6, bracketed, integer, or hexadecimal forms);
- URL userinfo (`user@`, `user:pass@`);
- fragments (`#...`);
- NUL bytes, control characters, whitespace, and backslashes;
- malformed ports (non-numeric, empty, leading zeros, out of range, extra colons);
- invalid hostnames (empty labels, leading or trailing hyphens, underscores, labels longer than
  63 characters, hostnames longer than 253 characters, numeric-only final labels, wildcards,
  CIDR notation, percent signs, brackets, and other forbidden characters);
- ambiguous or malformed URL forms and URLs longer than 8192 characters;
- destinations not present in the exact configured allowlist.

The URL host is canonicalized with the same rules as `NetworkDestination`: IDNA (Unicode)
hostnames are converted to lowercase ASCII punycode, Unicode dot separators are normalized, and a
single trailing DNS dot is removed. An omitted HTTPS port defaults to `443`. The hostname and port
used for allowlist matching, permission matching, and DNS resolution are the same canonical
values. A valid request path and query are preserved in the returned `AuthorizedNetworkTarget`;
fragments are rejected and never included. Malformed input is never silently transformed into a
different valid destination.

## HTTPS-only policy

Only `https` destinations are supported in this version. `http`, raw TCP/UDP, WebSocket schemes,
proxies, and arbitrary protocols are rejected or out of scope. The gateway does not read proxy
environment variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and similar) and does not import
`os` at all.

## DNS resolution and IP validation

DNS resolution happens only after the exact allowlist match and the Permission Model decision
succeed. The resolver is injectable for deterministic tests; the default resolver uses
`socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)` from the standard library and adds
no third-party dependency. Tests never perform real DNS or network calls.

The default resolver performs an absolute DNS lookup: it appends exactly one root dot to the
canonical hostname at the resolver call boundary (`api.example.com.`), so resolver search
suffixes and `ndots` settings cannot redirect the query to a different DNS name. The canonical
hostname itself is unchanged everywhere else: allowlist matching, permission scope,
`AuthorizedNetworkTarget.hostname`, and the TLS server hostname. Injected resolvers keep the
existing contract and receive the canonical hostname without a trailing dot.

The resolver must return an iterable of IP address strings. The gateway rejects resolver
exceptions, empty results, non-iterable or string/bytes results, non-string items, and values
that cannot be parsed by `ipaddress.ip_address`. Every returned address is validated; if any
address is unsafe, the entire DNS answer is rejected with `NetworkResolutionError`. Unsafe
addresses are never silently discarded while the remaining public addresses are accepted.

Rejected address classes include IPv4 private, loopback, link-local, unspecified, multicast,
reserved and other non-global ranges; IPv6 unique-local, loopback, link-local, unspecified,
multicast, site-local, reserved and other non-global ranges; IPv6 addresses with a scope
identifier; and IPv4-mapped IPv6 addresses whose embedded IPv4 address is unsafe. IPv4-mapped
IPv6 addresses are evaluated according to their embedded IPv4 address: the embedded address's
safety result is returned directly, and the outer IPv6 classification is not applied to mapped
addresses, so a mapped globally routable IPv4 address is accepted while mapped private, loopback,
link-local, reserved, or otherwise non-global IPv4 addresses are rejected. The check requires the
standard-library global-routability classification (`is_global`) in addition to explicit
`is_private`, `is_loopback`, `is_link_local`, `is_multicast`, `is_reserved`, `is_unspecified`,
and `is_site_local` checks, because the standard library classifies some multicast and
site-local addresses as globally routable. Valid addresses are deduplicated and returned in a
deterministic order (IPv4 before IPv6, numeric order within each family).

## DNS rebinding mitigation and its limits

The `AuthorizedNetworkTarget` returned by a successful authorization contains the exact validated
IP addresses as an immutable tuple of `ipaddress` objects. The gateway does not resolve the
hostname again after constructing the result, and it does not cache or reuse a previous
resolution: every `authorize_url` call makes a fresh authorization decision and a fresh
resolution.

A future transport must:

- connect only to one of the returned IP addresses;
- preserve the original canonical hostname for TLS SNI and certificate validation;
- never silently re-resolve the hostname;
- reauthorize every redirect target independently;
- never follow redirects without a new authorization decision.

This task does not implement that transport. The mitigation is only as strong as the future
transport's adherence to these obligations: a transport that ignores the pinned addresses,
performs its own DNS lookup, uses an unapproved proxy, or follows redirects without
reauthorization would defeat this boundary. The gateway also cannot prevent other code in the
same process from opening sockets directly.

## Immutable AuthorizedNetworkTarget contract

`AuthorizedNetworkTarget` is a frozen dataclass with:

- `scheme`: canonical `https`;
- `hostname`: canonical hostname;
- `port`: exact port;
- `request_target`: path and query without fragment, always starting with `/`;
- `addresses`: immutable, non-empty tuple of validated `IPv4Address`/`IPv6Address` objects;
- `tls_server_hostname`: the canonical hostname, never a pinned IP address.

It also exposes `destination` (the exact `NetworkDestination`) and `origin` (the exact canonical
origin). Direct construction validates the same invariants: HTTPS only; a hostname that is
already a valid canonical DNS hostname (the same canonicalization rules as `NetworkDestination`
are applied and the input must already equal its canonical form, so IP literals, malformed
labels, underscores, wildcards, CIDR forms, control characters, uppercase letters, trailing DNS
dots, and Unicode forms are rejected rather than normalized); a valid port; a request target
that starts with `/` and contains no fragment, backslash, control characters, or whitespace; a
non-empty tuple of safe addresses; and a TLS server hostname equal to the validated canonical
hostname. The object is immutable; attribute assignment and item assignment fail.

## Redirect reauthorization requirements

Automatic redirects are out of scope and prohibited in this gateway. The gateway performs no
HTTP requests and follows no redirects. Any future transport that encounters a redirect must
treat the redirect target as a new destination: parse and canonicalize it, require an exact
allowlist match, evaluate `network.connect` for the exact new origin, resolve DNS again, and
validate the new addresses. A redirect to another host, port, or scheme is never covered by the
original authorization.

## TLS hostname preservation

The TLS server hostname in the authorization result is always the canonical DNS hostname, not the
pinned IP address. A future transport must use it for SNI and certificate hostname validation
while connecting to one of the pinned addresses, so certificate validation remains bound to the
authorized name rather than to an IP address.

## Error handling and fail-closed behavior

Public exception hierarchy:

- `NetworkError`: base class.
- `NetworkConfigurationError`: invalid gateway configuration (destinations, policy, grants,
  resolver, or clock injection).
- `NetworkDestinationError`: invalid, unsupported, or disallowed destination or URL, including
  allowlist mismatch and invalid `AuthorizedNetworkTarget` construction.
- `NetworkAuthorizationError`: Permission Model denial or any authorization failure.
- `NetworkResolutionError`: DNS resolution failure, malformed resolver output, or an unsafe or
  mixed DNS answer.

Public messages are stable, static strings. They never include raw OS resolver error text,
resolved IP addresses, internal network topology, hostnames, credentials, environment values, or
other sensitive diagnostic details. Underlying exceptions are not chained into public exceptions
(`raise ... from None`). Every failure denies; denied requests are never converted into empty
successful results, and DNS is never queried for a denied request or an invalid destination.

## Test strategy

`tests/test_network.py` uses deterministic fake resolvers and injected clocks; no test depends on
public DNS, the Internet, or external services. The suite covers destination and gateway
configuration, URL validation and canonicalization, exact allowlist matching, Permission Model
enforcement (including missing, expired, not-yet-active, wrong-Agent, wrong-permission,
wrong-scope, policy-denied, evaluator-exception, and clock-failure cases), DNS and SSRF address
classes, mixed-answer rejection, IPv4-mapped IPv6 handling, the DNS rebinding contract, error
message information disclosure, and boundary checks. Boundary tests assert that no socket
connection or HTTP request occurs, that proxy environment variables are neither read nor
consulted, that the module imports only the standard library and `agent.permissions`, and that no
Tool or Plugin integration exists. Tests also assert that the resolver is never called for any
denied authorization or invalid destination.

## Application-level authorization versus OS-level egress enforcement

This gateway is an application-level authorization and destination-validation boundary. It does
not create firewall rules, OS network namespaces, Windows Firewall or Linux
iptables/nftables/Docker network isolation, or any sandbox. It does not prevent arbitrary network
access from other code running in the same process, and DNS validation alone is not a firewall.
Until `p6-sandbox` provides a tested OS-level boundary, untrusted code execution and third-party
Plugin execution remain disabled under ADR 0007.

## No network transport in this task

This task implements destination authorization and validation only. It opens no sockets, creates
no TCP or UDP connections, performs no HTTP requests, follows no redirects, uses no environment
proxy settings, exposes no raw socket API, executes no subprocesses, reads no secrets or
environment credentials, invokes no Tools or Plugins, modifies no permission grants, persists no
network policy, and adds no database tables, migrations, configuration, or dependencies.

## Future transport obligations and bypass risk

A future transport layer must consume `AuthorizedNetworkTarget` and connect only to its pinned
addresses while preserving `tls_server_hostname` for TLS. It must reauthorize every redirect
target independently and must not perform its own DNS resolution or use an unapproved proxy. A
transport that bypasses the gateway, ignores the pinned addresses, or re-resolves the hostname
would defeat this boundary; the gateway cannot enforce those obligations on code that does not
use it.

## Explicitly unsupported capabilities

HTTP client or request execution, TCP/UDP socket transport, proxy support, automatic redirects,
firewall rules, OS network namespaces, Windows Firewall integration, Linux iptables/nftables
integration, Docker network isolation, sandbox implementation, Tool Registry wiring, Plugin
integration, Runtime/Worker/Dispatch integration, human approval, audit persistence, database
changes, migrations, configuration expansion, dependency changes, environment-variable changes,
secrets integration, Permission Model modifications, Roadmap changes, and `PROJECT_STATE.md`
changes are out of scope for this task. Delivery of network capabilities to Tools, Plugins, or the
Runtime belongs to later roadmap tasks.
