from __future__ import annotations

import ast
import dataclasses
import http.client
import inspect
import ipaddress
import os
import socket
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest

import agent.network as network_module
from agent.network import (
    DEFAULT_HTTPS_PORT,
    NETWORK_CONNECT,
    NETWORK_SCOPE_KIND,
    AuthorizedNetworkTarget,
    NetworkAuthorizationError,
    NetworkConfigurationError,
    NetworkDestination,
    NetworkDestinationError,
    NetworkError,
    NetworkGateway,
    NetworkResolutionError,
)
from agent.permissions import (
    AuthorizationDecision,
    GrantSource,
    PermissionDefinition,
    PermissionGrant,
    PermissionPolicy,
    PermissionRequirement,
    PermissionScope,
)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
AGENT = "agent-a"
OTHER_AGENT = "agent-b"
OWNER = "owner-a"
HOST = "api.example.com"
ORIGIN = "https://api.example.com:443"
PUBLIC_V4 = "93.184.216.34"
PUBLIC_V4_OTHER = "1.1.1.1"
PUBLIC_V6 = "2606:4700:4700::1111"


class FakeResolver:
    def __init__(self, addresses=(), error=None):
        self.addresses = tuple(addresses)
        self.error = error
        self.calls = []

    def __call__(self, hostname, port):
        self.calls.append((hostname, port))
        if self.error is not None:
            raise self.error
        return self.addresses


class FakeClock:
    def __init__(self, value=NOW, error=None):
        self.value = value
        self.error = error
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.value


def _scope(origin: str = ORIGIN, kind: str = NETWORK_SCOPE_KIND) -> PermissionScope:
    return PermissionScope(kind, origin)


def _requirement(
    permission_id: str = NETWORK_CONNECT, origin: str = ORIGIN, kind: str = NETWORK_SCOPE_KIND
) -> PermissionRequirement:
    return PermissionRequirement(permission_id, _scope(origin, kind))


def _policy(*requirements: PermissionRequirement) -> PermissionPolicy:
    ids = tuple(dict.fromkeys(item.permission_id for item in requirements))
    return PermissionPolicy(
        definitions=tuple(PermissionDefinition(item, f"Permission {item}") for item in ids),
        allowed_requirements=requirements,
    )


def _grant(
    requirement: PermissionRequirement,
    *,
    agent_id: str = AGENT,
    grantor_id: str = OWNER,
    created_at: datetime = NOW - timedelta(hours=1),
    expires_at: datetime | None = None,
    source: GrantSource = GrantSource.OWNER,
) -> PermissionGrant:
    return PermissionGrant(
        grant_id="grant-1",
        agent_id=agent_id,
        permission_id=requirement.permission_id,
        scope=requirement.scope,
        source=source,
        grantor_id=grantor_id,
        reason="Approved network destination",
        created_at=created_at,
        expires_at=expires_at,
    )


def _destination(hostname: str = HOST, port: int = DEFAULT_HTTPS_PORT) -> NetworkDestination:
    return NetworkDestination(scheme="https", hostname=hostname, port=port)


def _gateway(
    destinations=None,
    *,
    origin: str = ORIGIN,
    policy=None,
    grants=None,
    resolver=None,
    clock=None,
) -> NetworkGateway:
    requirement = _requirement(origin=origin)
    return NetworkGateway(
        destinations if destinations is not None else (_destination(),),
        policy=policy if policy is not None else _policy(requirement),
        grants=grants if grants is not None else (_grant(requirement),),
        resolver=resolver if resolver is not None else FakeResolver([PUBLIC_V4]),
        clock=clock if clock is not None else FakeClock(),
    )


class TestNetworkDestinationConfiguration:
    def test_valid_https_destination_defaults(self):
        destination = NetworkDestination(hostname=HOST)
        assert destination.scheme == "https"
        assert destination.hostname == HOST
        assert destination.port == 443
        assert destination.origin == ORIGIN

    def test_explicit_scheme_and_port(self):
        destination = NetworkDestination(scheme="https", hostname=HOST, port=8443)
        assert destination.origin == "https://api.example.com:8443"

    def test_scheme_is_canonicalized_case_insensitively(self):
        assert NetworkDestination(scheme="HTTPS", hostname=HOST).scheme == "https"

    def test_hostname_is_canonicalized_to_lowercase(self):
        destination = NetworkDestination(hostname="API.Example.COM")
        assert destination.hostname == HOST
        assert destination == NetworkDestination(hostname=HOST)

    def test_idna_hostname_is_canonicalized(self):
        destination = NetworkDestination(hostname="münchen.de")
        assert destination.hostname == "xn--mnchen-3ya.de"
        assert NetworkDestination(hostname="MÜNCHEN.de") == destination

    def test_unicode_dot_separator_is_canonicalized(self):
        assert NetworkDestination(hostname="api。example。com").hostname == HOST

    def test_trailing_dot_is_normalized(self):
        destination = NetworkDestination(hostname="api.example.com.")
        assert destination.hostname == HOST
        assert destination == NetworkDestination(hostname=HOST)

    @pytest.mark.parametrize("port", [1, 443, 8443, 65535])
    def test_valid_custom_port(self, port):
        assert NetworkDestination(hostname=HOST, port=port).port == port

    @pytest.mark.parametrize(
        "scheme", ["http", "ftp", "ws", "wss", "file", "", " https", "https ", None, 443]
    )
    def test_invalid_scheme_is_rejected(self, scheme):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(scheme=scheme, hostname=HOST)

    @pytest.mark.parametrize(
        "hostname",
        [
            "",
            " ",
            "api example.com",
            " api.example.com",
            "api.example.com ",
            "api..example.com",
            ".api.example.com",
            "api.example.com..",
            "-api.example.com",
            "api-.example.com",
            "api_example.com",
            "api.example.com:443",
            "api.example.com/path",
            "api.example.com\\path",
            "api.example.com@evil.com",
            "api.example.com?x=1",
            "api.example.com#frag",
            "api.example.com%00",
            "api.example.com\x00",
            "api.example.com\n",
            "api.example.com\t",
            "a" * 64 + ".com",
            ".".join(["a" * 63] * 4 + ["com"]),
            None,
            123,
        ],
    )
    def test_invalid_hostname_is_rejected(self, hostname):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=hostname)

    @pytest.mark.parametrize(
        "hostname",
        [
            "127.0.0.1",
            "8.8.8.8",
            "::1",
            "[::1]",
            "0x7f000001",
            "2130706433",
            "127.1",
            "999.1.1.1",
            "0177.0.0.1",
        ],
    )
    def test_ip_literal_hostname_is_rejected(self, hostname):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=hostname)

    @pytest.mark.parametrize(
        "hostname",
        [
            "*.example.com",
            "api.*.com",
            "*",
            "api.example.*",
            "10.0.0.0/8",
            "api.example.com/24",
        ],
    )
    def test_wildcard_and_cidr_hostnames_are_rejected(self, hostname):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=hostname)

    @pytest.mark.parametrize("port", [0, 65536, -1, 70000, "443", 443.0, None, True, False])
    def test_invalid_port_is_rejected(self, port):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=HOST, port=port)

    def test_boolean_port_is_rejected(self):
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=HOST, port=True)

    def test_destination_exceeding_scope_value_limit_is_rejected(self):
        too_long = ".".join(["a" * 60] * 4 + ["com"])
        with pytest.raises(NetworkDestinationError):
            NetworkDestination(hostname=too_long)
        accepted = ".".join(["a" * 60] * 3 + ["com"])
        assert NetworkDestination(hostname=accepted).hostname == accepted

    def test_destination_is_immutable_and_hashable(self):
        destination = _destination()
        with pytest.raises(dataclasses.FrozenInstanceError):
            destination.hostname = "other.example.com"  # type: ignore[misc]
        assert hash(destination) == hash(_destination())
        assert len({destination, _destination()}) == 1


class TestNetworkGatewayConfiguration:
    def test_valid_configuration(self):
        gateway = _gateway()
        assert gateway.destinations == (_destination(),)
        assert isinstance(gateway.destinations, tuple)

    def test_empty_allowlist_is_rejected(self):
        with pytest.raises(NetworkConfigurationError):
            _gateway(destinations=())

    def test_duplicate_canonical_destinations_are_rejected(self):
        with pytest.raises(NetworkConfigurationError):
            _gateway(
                destinations=(
                    NetworkDestination(hostname="API.Example.COM."),
                    NetworkDestination(hostname="api.example.com"),
                )
            )

    def test_distinct_ports_are_distinct_destinations(self):
        gateway = _gateway(destinations=(_destination(), _destination(port=8443)))
        assert len(gateway.destinations) == 2

    @pytest.mark.parametrize(
        "destinations", [None, 123, "api.example.com", b"api.example.com", object()]
    )
    def test_malformed_destination_collection_is_rejected(self, destinations):
        with pytest.raises(NetworkConfigurationError):
            NetworkGateway(destinations, policy=_policy(_requirement()))

    @pytest.mark.parametrize("entry", ["api.example.com", 123, None, object()])
    def test_malformed_destination_entry_is_rejected(self, entry):
        with pytest.raises(NetworkConfigurationError):
            NetworkGateway((entry,), policy=_policy(_requirement()))

    @pytest.mark.parametrize("policy", [None, object(), "policy", ()])
    def test_malformed_policy_is_rejected(self, policy):
        with pytest.raises(NetworkConfigurationError):
            NetworkGateway((_destination(),), policy=policy)

    @pytest.mark.parametrize("grants", [None, 123, "grant", b"grant", object()])
    def test_malformed_grant_collection_is_rejected(self, grants):
        with pytest.raises(NetworkConfigurationError):
            NetworkGateway((_destination(),), policy=_policy(_requirement()), grants=grants)

    @pytest.mark.parametrize("entry", ["grant", 123, None, object()])
    def test_malformed_grant_entry_is_rejected(self, entry):
        with pytest.raises(NetworkConfigurationError):
            NetworkGateway((_destination(),), policy=_policy(_requirement()), grants=(entry,))

    @pytest.mark.parametrize("resolver", ["resolver", 123, object()])
    def test_invalid_resolver_injection_is_rejected(self, resolver):
        with pytest.raises(NetworkConfigurationError):
            _gateway(resolver=resolver)

    @pytest.mark.parametrize("clock", ["clock", 123, object()])
    def test_invalid_clock_injection_is_rejected(self, clock):
        with pytest.raises(NetworkConfigurationError):
            _gateway(clock=clock)


class TestUrlValidation:
    def test_valid_https_url_returns_pinned_target(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        target = gateway.authorize_url(agent_id=AGENT, url="https://api.example.com/v1/status")
        assert target.scheme == "https"
        assert target.hostname == HOST
        assert target.port == 443
        assert target.request_target == "/v1/status"
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)
        assert target.tls_server_hostname == HOST
        assert target.origin == ORIGIN
        assert target.destination == _destination()
        assert resolver.calls == [(HOST, 443)]

    def test_default_port_is_normalized(self):
        target = _gateway().authorize_url(AGENT, "https://api.example.com/v1")
        assert target.port == 443

    def test_custom_port_is_preserved(self):
        gateway = _gateway(
            destinations=(_destination(port=8443),), origin="https://api.example.com:8443"
        )
        target = gateway.authorize_url(AGENT, "https://api.example.com:8443/health")
        assert target.port == 8443
        assert target.origin == "https://api.example.com:8443"

    def test_query_is_preserved(self):
        target = _gateway().authorize_url(AGENT, "https://api.example.com/v1/status?limit=10&x=1")
        assert target.request_target == "/v1/status?limit=10&x=1"

    def test_empty_path_becomes_root(self):
        assert _gateway().authorize_url(AGENT, "https://api.example.com").request_target == "/"
        assert (
            _gateway().authorize_url(AGENT, "https://api.example.com?x=1").request_target == "/?x=1"
        )

    def test_percent_encoded_path_is_preserved(self):
        target = _gateway().authorize_url(AGENT, "https://api.example.com/v1/a%20b/c%2Fd")
        assert target.request_target == "/v1/a%20b/c%2Fd"

    def test_url_hostname_is_canonicalized(self):
        target = _gateway().authorize_url(AGENT, "https://API.Example.COM.:443/v1")
        assert target.hostname == HOST
        assert target.tls_server_hostname == HOST

    def test_resolver_receives_canonical_hostname_and_port(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        gateway.authorize_url(AGENT, "https://API.Example.COM.:443/v1")
        assert resolver.calls == [(HOST, 443)]

    def test_idna_url_matches_canonical_allowlist(self):
        destination = NetworkDestination(hostname="münchen.de")
        requirement = _requirement(origin=destination.origin)
        gateway = NetworkGateway(
            (destination,),
            policy=_policy(requirement),
            grants=(_grant(requirement),),
            resolver=FakeResolver([PUBLIC_V4]),
            clock=FakeClock(),
        )
        target = gateway.authorize_url(AGENT, "https://MÜNCHEN.de/v1")
        assert target.hostname == "xn--mnchen-3ya.de"
        assert target.tls_server_hostname == "xn--mnchen-3ya.de"
        assert target.origin == "https://xn--mnchen-3ya.de:443"

    @pytest.mark.parametrize(
        "url",
        [
            "http://api.example.com/v1",
            "ftp://api.example.com/v1",
            "file:///etc/passwd",
            "ws://api.example.com/v1",
            "gopher://api.example.com/",
            "https:///v1",
            "https://",
            "https:api.example.com/v1",
            "https://127.0.0.1/v1",
            "https://[::1]/v1",
            "https://8.8.8.8/v1",
            "https://user:pass@api.example.com/v1",
            "https://user@api.example.com/v1",
            "https://api.example.com/v1#fragment",
            "https://api.example.com/#",
            "https://api.example.com:abc/v1",
            "https://api.example.com:0/v1",
            "https://api.example.com:65536/v1",
            "https://api.example.com:/v1",
            "https://api.example.com:0443/v1",
            "https://api.example.com:443:80/v1",
            "https://api.example.com:+443/v1",
            "https://api..example.com/v1",
            "https://-api.example.com/v1",
            "https://api_example.com/v1",
            "https://*.example.com/v1",
            "https://api.*.com/v1",
            "https://api.example.com/v1\x00",
            "https://api.example.com/v1\x1f",
            "https://api.example.com/v1\x7f",
            "https://api.example.com/v1\nx",
            "https://api.example.com\\@evil.com/v1",
            "https://api.example.com/v1\\x",
            "",
            "api.example.com/v1",
            "//api.example.com/v1",
            "https://api.example.com/v1 path",
            "https://api.example.com /v1",
            "https://api.example.com/v1\t",
            "https://api.example.com/" + "a" * 9000,
            None,
            123,
            b"https://api.example.com/v1",
        ],
    )
    def test_invalid_url_is_rejected_without_dns(self, url):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        with pytest.raises(NetworkDestinationError):
            gateway.authorize_url(AGENT, url)
        assert resolver.calls == []

    @pytest.mark.parametrize(
        "url",
        [
            "https://api.example.org/v1",
            "https://sub.api.example.com/v1",
            "https://example.com/v1",
            "https://api.example.com:8443/v1",
            "https://api.example.com.evil.com/v1",
            "http://api.example.com/v1",
        ],
    )
    def test_destination_not_in_exact_allowlist_is_rejected_without_dns(self, url):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        with pytest.raises(NetworkDestinationError):
            gateway.authorize_url(AGENT, url)
        assert resolver.calls == []

    def test_allowlist_port_does_not_authorize_another_port(self):
        gateway = _gateway(
            destinations=(_destination(port=8443),), origin="https://api.example.com:8443"
        )
        with pytest.raises(NetworkDestinationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")


class TestPermissionEnforcement:
    def test_exact_agent_and_grant_is_allowed(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        target = gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)
        assert resolver.calls == [(HOST, 443)]

    def test_missing_grant_denies_without_dns(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(grants=(), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_grant_for_another_agent_denies_without_dns(self):
        requirement = _requirement()
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(grants=(_grant(requirement, agent_id=OTHER_AGENT),), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_grant_for_another_agent_does_not_authorize_this_agent(self):
        requirement = _requirement()
        gateway = _gateway(grants=(_grant(requirement, agent_id=OTHER_AGENT),))
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        target = gateway.authorize_url(OTHER_AGENT, "https://api.example.com/v1")
        assert target.hostname == HOST

    def test_wrong_permission_denies_without_dns(self):
        requirement = _requirement(permission_id="network.read")
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(
            policy=_policy(requirement), grants=(_grant(requirement),), resolver=resolver
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_grant_for_another_permission_denies(self):
        connect = _requirement()
        other = _requirement(permission_id="network.read")
        gateway = _gateway(policy=_policy(connect, other), grants=(_grant(other),))
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")

    def test_wrong_scope_kind_denies_without_dns(self):
        requirement = _requirement()
        wrong = _requirement(kind="filesystem_root")
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(
            policy=_policy(requirement, wrong), grants=(_grant(wrong),), resolver=resolver
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_wrong_scope_value_denies_without_dns(self):
        requirement = _requirement()
        wrong = _requirement(origin="https://api.example.com:8443")
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(
            policy=_policy(requirement, wrong), grants=(_grant(wrong),), resolver=resolver
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_grant_for_another_destination_does_not_authorize_this_destination(self):
        requirement = _requirement()
        other = _requirement(origin="https://other.example.com:443")
        gateway = _gateway(
            destinations=(_destination(), _destination(hostname="other.example.com")),
            policy=_policy(requirement, other),
            grants=(_grant(other),),
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        target = gateway.authorize_url(AGENT, "https://other.example.com/v1")
        assert target.hostname == "other.example.com"

    def test_expired_grant_denies_without_dns(self):
        requirement = _requirement()
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(
            grants=(_grant(requirement, expires_at=NOW - timedelta(seconds=1)),), resolver=resolver
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_grant_not_active_yet_denies_without_dns(self):
        requirement = _requirement()
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(
            grants=(_grant(requirement, created_at=NOW + timedelta(hours=1)),), resolver=resolver
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_policy_denial_denies_without_dns(self):
        requirement = _requirement()
        policy = PermissionPolicy(
            definitions=(PermissionDefinition(NETWORK_CONNECT, "Connect to a destination"),),
            allowed_requirements=(),
        )
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(policy=policy, grants=(_grant(requirement),), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_missing_permission_definition_denies_without_dns(self):
        requirement = _requirement()
        policy = PermissionPolicy(definitions=(), allowed_requirements=())
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(policy=policy, grants=(_grant(requirement),), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_authorization_evaluator_exception_denies_without_dns(self, monkeypatch):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)

        def failing_evaluator(**kwargs):
            raise RuntimeError("internal evaluator failure")

        monkeypatch.setattr(network_module, "evaluate_permissions", failing_evaluator)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_unexpected_evaluator_result_denies_without_dns(self, monkeypatch):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        monkeypatch.setattr(network_module, "evaluate_permissions", lambda **kwargs: object())
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_denied_decision_denies_without_dns(self, monkeypatch):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        monkeypatch.setattr(
            network_module,
            "evaluate_permissions",
            lambda **kwargs: AuthorizationDecision(False, "grant_missing"),
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_naive_clock_result_denies_without_dns(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(clock=FakeClock(datetime(2026, 12, 26, 12, 0)), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_clock_exception_denies_without_dns(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(clock=FakeClock(error=RuntimeError("clock broke")), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_non_datetime_clock_result_denies_without_dns(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(clock=FakeClock("now"), resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == []

    @pytest.mark.parametrize("agent_id", ["", " ", " agent-a", "agent-a ", None, 123])
    def test_invalid_agent_identity_denies_without_dns(self, agent_id):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(agent_id, "https://api.example.com/v1")
        assert resolver.calls == []

    def test_default_clock_uses_current_utc_time(self):
        requirement = _requirement()
        active = _grant(requirement, created_at=datetime.now(UTC) - timedelta(hours=1))
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(active,),
            resolver=FakeResolver([PUBLIC_V4]),
        )
        assert gateway.authorize_url(AGENT, "https://api.example.com/v1").hostname == HOST

    def test_default_clock_denies_expired_grant(self):
        requirement = _requirement()
        expired = _grant(
            requirement,
            created_at=datetime.now(UTC) - timedelta(hours=2),
            expires_at=datetime.now(UTC) - timedelta(hours=1),
        )
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(expired,),
            resolver=FakeResolver([PUBLIC_V4]),
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")


class TestPermissionEvaluatorContract:
    def test_gateway_uses_existing_evaluator_with_exact_requirement(self, monkeypatch):
        recorded = {}

        def spy(**kwargs):
            recorded.update(kwargs)
            return AuthorizationDecision(True, "allowed")

        monkeypatch.setattr(network_module, "evaluate_permissions", spy)
        requirement = _requirement()
        policy = _policy(requirement)
        grant = _grant(requirement)
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(policy=policy, grants=(grant,), resolver=resolver)
        target = gateway.authorize_url(AGENT, "https://api.example.com/v1/status")
        assert target.hostname == HOST
        assert recorded["agent_id"] == AGENT
        assert recorded["now"] == NOW
        assert recorded["policy"] is policy
        assert tuple(recorded["grants"]) == (grant,)
        requirements = tuple(recorded["requirements"])
        assert requirements == (
            PermissionRequirement(
                NETWORK_CONNECT, PermissionScope(NETWORK_SCOPE_KIND, "https://api.example.com:443")
            ),
        )
        assert requirements[0].permission_id == "network.connect"
        assert requirements[0].scope.kind == "network_destination"
        assert requirements[0].scope.value == "https://api.example.com:443"
        assert resolver.calls == [(HOST, 443)]

    def test_scope_value_uses_exact_canonical_origin_with_custom_port(self, monkeypatch):
        recorded = {}

        def spy(**kwargs):
            recorded.update(kwargs)
            return AuthorizationDecision(True, "allowed")

        monkeypatch.setattr(network_module, "evaluate_permissions", spy)
        gateway = _gateway(
            destinations=(_destination(port=8443),), origin="https://api.example.com:8443"
        )
        gateway.authorize_url(AGENT, "https://api.example.com:8443/v1")
        requirements = tuple(recorded["requirements"])
        assert requirements[0].scope.value == "https://api.example.com:8443"

    def test_evaluator_is_called_once_per_request(self, monkeypatch):
        calls = []

        def spy(**kwargs):
            calls.append(kwargs)
            return AuthorizationDecision(True, "allowed")

        monkeypatch.setattr(network_module, "evaluate_permissions", spy)
        gateway = _gateway()
        gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert len(calls) == 1


class TestDnsAndSsrf:
    def test_public_ipv4_resolution(self):
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)

    def test_public_ipv6_resolution(self):
        target = _gateway(resolver=FakeResolver([PUBLIC_V6])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.addresses == (ipaddress.IPv6Address(PUBLIC_V6),)

    def test_multiple_public_addresses_are_ordered_deterministically(self):
        resolver = FakeResolver([PUBLIC_V6, PUBLIC_V4_OTHER, PUBLIC_V4])
        target = _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")
        assert target.addresses == (
            ipaddress.IPv4Address(PUBLIC_V4_OTHER),
            ipaddress.IPv4Address(PUBLIC_V4),
            ipaddress.IPv6Address(PUBLIC_V6),
        )

    def test_duplicate_addresses_are_normalized(self):
        resolver = FakeResolver([PUBLIC_V4, PUBLIC_V4, PUBLIC_V6, "2606:4700:4700:0:0:0:0:1111"])
        target = _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")
        assert target.addresses == (
            ipaddress.IPv4Address(PUBLIC_V4),
            ipaddress.IPv6Address(PUBLIC_V6),
        )

    def test_deterministic_ordering_is_independent_of_resolver_order(self):
        first = _gateway(resolver=FakeResolver([PUBLIC_V6, PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        second = _gateway(resolver=FakeResolver([PUBLIC_V4, PUBLIC_V6])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert first.addresses == second.addresses

    def test_empty_dns_response_is_rejected(self):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver([])).authorize_url(AGENT, "https://api.example.com/v1")

    def test_resolver_exception_is_rejected(self):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver(error=OSError("dns failure"))).authorize_url(
                AGENT, "https://api.example.com/v1"
            )

    @pytest.mark.parametrize("response", [None, 123, "93.184.216.34", b"93.184.216.34", object()])
    def test_malformed_resolver_response_is_rejected(self, response):
        def resolver(hostname, port):
            return response

        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")

    @pytest.mark.parametrize(
        "address",
        [
            "not-an-ip",
            "93.184.216.34/24",
            " 93.184.216.34",
            "93.184.216.34:443",
            "999.1.1.1",
            "fe80::1%eth0",
            "",
            "0x5d.0xb8.0xd8.0x22",
        ],
    )
    def test_malformed_address_is_rejected(self, address):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver([address])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )

    @pytest.mark.parametrize(
        "item", [123, None, b"93.184.216.34", ipaddress.IPv4Address(PUBLIC_V4)]
    )
    def test_non_string_address_is_rejected(self, item):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver([item])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )

    @pytest.mark.parametrize(
        "address",
        [
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.1",
            "127.0.0.1",
            "127.0.0.2",
            "169.254.169.254",
            "0.0.0.0",
            "224.0.0.1",
            "239.255.255.250",
            "240.0.0.1",
            "255.255.255.255",
            "192.0.2.1",
            "198.18.0.1",
            "100.64.0.1",
            "198.51.100.1",
            "203.0.113.1",
            "fc00::1",
            "fd12:3456::1",
            "::1",
            "fe80::1",
            "::",
            "ff02::1",
            "2001:db8::1",
            "fec0::1",
            "64:ff9b::808:808",
            "::ffff:127.0.0.1",
            "::ffff:10.0.0.1",
            "::ffff:169.254.169.254",
        ],
    )
    def test_unsafe_address_is_rejected(self, address):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver([address])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )

    def test_ipv4_mapped_public_address_is_accepted(self):
        target = _gateway(resolver=FakeResolver(["::ffff:93.184.216.34"])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.addresses == (ipaddress.IPv6Address("::ffff:93.184.216.34"),)

    @pytest.mark.parametrize(
        "address",
        [
            "::ffff:10.0.0.1",
            "::ffff:172.16.0.1",
            "::ffff:192.168.1.1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "::ffff:0.0.0.0",
            "::ffff:224.0.0.1",
            "::ffff:240.0.0.1",
            "::ffff:255.255.255.255",
            "::ffff:192.0.2.1",
            "::ffff:198.18.0.1",
            "::ffff:100.64.0.1",
        ],
    )
    def test_ipv4_mapped_unsafe_address_is_rejected(self, address):
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=FakeResolver([address])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )

    @pytest.mark.parametrize(
        "embedded",
        [
            "93.184.216.34",
            "1.1.1.1",
            "10.0.0.1",
            "127.0.0.1",
            "169.254.169.254",
            "0.0.0.0",
            "224.0.0.1",
            "240.0.0.1",
            "192.0.2.1",
            "100.64.0.1",
        ],
    )
    def test_ipv4_mapped_safety_matches_embedded_ipv4(self, embedded):
        mapped = ipaddress.IPv6Address(f"::ffff:{embedded}")
        assert network_module._is_safe_address(mapped) == network_module._is_safe_address(
            ipaddress.IPv4Address(embedded)
        )

    @pytest.mark.parametrize(
        "unsafe", ["10.0.0.1", "127.0.0.1", "169.254.169.254", "::1", "fc00::1", "::ffff:127.0.0.1"]
    )
    def test_mixed_public_and_unsafe_answers_are_rejected_in_full(self, unsafe):
        resolver = FakeResolver([PUBLIC_V4, unsafe, PUBLIC_V6])
        with pytest.raises(NetworkResolutionError):
            _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")

    def test_unsafe_answer_rejects_entire_result_without_disclosure(self):
        resolver = FakeResolver([PUBLIC_V4, "10.0.0.1"])
        with pytest.raises(NetworkResolutionError) as excinfo:
            _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")
        assert str(excinfo.value) == "network destination resolved to a disallowed address"
        assert "10.0.0.1" not in str(excinfo.value)
        assert PUBLIC_V4 not in str(excinfo.value)


class TestDnsRebindingContract:
    def test_target_pins_exact_resolved_addresses(self):
        resolver = FakeResolver([PUBLIC_V4, PUBLIC_V6])
        target = _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")
        assert target.addresses == (
            ipaddress.IPv4Address(PUBLIC_V4),
            ipaddress.IPv6Address(PUBLIC_V6),
        )
        assert isinstance(target.addresses, tuple)
        assert resolver.calls == [(HOST, 443)]

    def test_target_is_immutable(self):
        target = _gateway().authorize_url(AGENT, "https://api.example.com/v1")
        with pytest.raises(dataclasses.FrozenInstanceError):
            target.hostname = "other.example.com"  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            target.addresses = ()  # type: ignore[misc]
        with pytest.raises(TypeError):
            target.addresses[0] = ipaddress.IPv4Address(PUBLIC_V4_OTHER)  # type: ignore[index]

    def test_no_later_resolver_call_occurs_after_result_creation(self):
        resolver = FakeResolver([PUBLIC_V4])
        target = _gateway(resolver=resolver).authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == [(HOST, 443)]
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)
        assert target.tls_server_hostname == HOST
        assert target.request_target == "/v1"
        assert resolver.calls == [(HOST, 443)]

    def test_tls_hostname_remains_canonical_hostname(self):
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://API.Example.COM./v1"
        )
        assert target.hostname == HOST
        assert target.tls_server_hostname == HOST
        assert target.tls_server_hostname != PUBLIC_V4

    def test_target_does_not_replace_hostname_with_ip_address(self):
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.hostname == HOST
        assert target.origin == ORIGIN
        assert target.destination == _destination()

    def test_each_authorization_resolves_fresh(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        gateway.authorize_url(AGENT, "https://api.example.com/v1")
        gateway.authorize_url(AGENT, "https://api.example.com/v2")
        assert resolver.calls == [(HOST, 443), (HOST, 443)]

    def test_target_rejects_unsafe_addresses_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1",
                addresses=(ipaddress.IPv4Address("10.0.0.1"),),
                tls_server_hostname=HOST,
            )

    def test_target_rejects_mismatched_tls_hostname_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1",
                addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
                tls_server_hostname=PUBLIC_V4,
            )

    def test_target_rejects_empty_addresses_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1",
                addresses=(),
                tls_server_hostname=HOST,
            )

    def test_target_rejects_fragment_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1#fragment",
                addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
                tls_server_hostname=HOST,
            )

    def test_target_accepts_ipv4_mapped_public_address_on_direct_construction(self):
        target = AuthorizedNetworkTarget(
            scheme="https",
            hostname=HOST,
            port=443,
            request_target="/v1",
            addresses=(ipaddress.IPv6Address("::ffff:93.184.216.34"),),
            tls_server_hostname=HOST,
        )
        assert target.addresses == (ipaddress.IPv6Address("::ffff:93.184.216.34"),)

    @pytest.mark.parametrize(
        "address",
        [
            "::ffff:10.0.0.1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "::ffff:0.0.0.0",
            "::ffff:224.0.0.1",
            "::ffff:240.0.0.1",
            "::ffff:192.0.2.1",
            "::ffff:100.64.0.1",
        ],
    )
    def test_target_rejects_ipv4_mapped_unsafe_address_on_direct_construction(self, address):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1",
                addresses=(ipaddress.IPv6Address(address),),
                tls_server_hostname=HOST,
            )

    def test_target_rejects_backslash_in_request_target_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1\\evil",
                addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
                tls_server_hostname=HOST,
            )

    def test_target_accepts_valid_canonical_construction(self):
        target = AuthorizedNetworkTarget(
            scheme="https",
            hostname=HOST,
            port=443,
            request_target="/v1/status?x=1",
            addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
            tls_server_hostname=HOST,
        )
        assert target.hostname == HOST
        assert target.tls_server_hostname == HOST
        assert target.destination == _destination()
        assert target.origin == ORIGIN

    def test_target_accepts_canonical_idna_hostname(self):
        target = AuthorizedNetworkTarget(
            scheme="https",
            hostname="xn--mnchen-3ya.de",
            port=443,
            request_target="/",
            addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
            tls_server_hostname="xn--mnchen-3ya.de",
        )
        assert target.hostname == "xn--mnchen-3ya.de"

    @pytest.mark.parametrize(
        "hostname",
        [
            "127.0.0.1",
            "8.8.8.8",
            "::1",
            "[::1]",
            "0x7f000001",
            "2130706433",
            "API.Example.COM",
            "api.example.com.",
            "api.example.com..",
            "münchen.de",
            "bad_hostname",
            "api..example.com",
            "-api.example.com",
            "api-.example.com",
            "*.example.com",
            "api.example.com/24",
            "api.example.com\x00",
            "api.example.com\n",
            "api.example.com ",
            "",
            None,
            123,
        ],
    )
    def test_target_rejects_non_canonical_or_invalid_hostname_on_direct_construction(
        self, hostname
    ):
        with pytest.raises(NetworkDestinationError) as excinfo:
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=hostname,
                port=443,
                request_target="/v1",
                addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
                tls_server_hostname=hostname,
            )
        assert str(excinfo.value) == "authorized target is invalid"

    def test_target_rejects_non_canonical_tls_hostname_on_direct_construction(self):
        with pytest.raises(NetworkDestinationError):
            AuthorizedNetworkTarget(
                scheme="https",
                hostname=HOST,
                port=443,
                request_target="/v1",
                addresses=(ipaddress.IPv4Address(PUBLIC_V4),),
                tls_server_hostname="API.Example.COM",
            )

    def test_gateway_generated_target_satisfies_direct_construction_invariants(self):
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://API.Example.COM.:443/v1/status?x=1"
        )
        rebuilt = AuthorizedNetworkTarget(
            scheme=target.scheme,
            hostname=target.hostname,
            port=target.port,
            request_target=target.request_target,
            addresses=target.addresses,
            tls_server_hostname=target.tls_server_hostname,
        )
        assert rebuilt == target
        assert target.hostname == HOST
        assert target.tls_server_hostname == HOST
        assert target.request_target == "/v1/status?x=1"


class TestInformationDisclosure:
    def test_resolver_exception_text_is_not_exposed(self):
        secret = "internal resolver db.internal.local 10.1.2.3 secret-token"
        with pytest.raises(NetworkResolutionError) as excinfo:
            _gateway(resolver=FakeResolver(error=RuntimeError(secret))).authorize_url(
                AGENT, "https://api.example.com/v1"
            )
        message = str(excinfo.value)
        assert message == "network destination could not be resolved"
        assert "internal" not in message
        assert "10.1.2.3" not in message
        assert "secret-token" not in message
        assert excinfo.value.__cause__ is None
        assert excinfo.value.__suppress_context__ is True

    def test_unsafe_address_is_not_disclosed(self):
        with pytest.raises(NetworkResolutionError) as excinfo:
            _gateway(resolver=FakeResolver(["10.0.0.1"])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )
        assert str(excinfo.value) == "network destination resolved to a disallowed address"
        assert "10.0.0.1" not in str(excinfo.value)

    def test_authorization_error_does_not_disclose_internal_details(self):
        with pytest.raises(NetworkAuthorizationError) as excinfo:
            _gateway(grants=()).authorize_url(AGENT, "https://api.example.com/v1")
        assert str(excinfo.value) == "network access is not authorized"
        assert excinfo.value.__cause__ is None

    def test_environment_credentials_are_not_exposed(self, monkeypatch):
        monkeypatch.setenv("AGENT_TEST_SECRET", "super-secret-value")
        with pytest.raises(NetworkResolutionError) as excinfo:
            _gateway(resolver=FakeResolver(error=RuntimeError("super-secret-value"))).authorize_url(
                AGENT, "https://api.example.com/v1"
            )
        assert "super-secret-value" not in str(excinfo.value)

    def test_error_messages_do_not_include_hostname_or_resolver_details(self):
        with pytest.raises(NetworkDestinationError) as excinfo:
            _gateway().authorize_url(AGENT, "https://other.example.com/v1")
        assert str(excinfo.value) == "network destination is not allowed"
        assert "other.example.com" not in str(excinfo.value)

    def test_error_hierarchy(self):
        assert issubclass(NetworkConfigurationError, NetworkError)
        assert issubclass(NetworkDestinationError, NetworkError)
        assert issubclass(NetworkAuthorizationError, NetworkError)
        assert issubclass(NetworkResolutionError, NetworkError)
        assert issubclass(NetworkError, Exception)


class TestBoundary:
    def test_gateway_performs_no_socket_connection(self, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("socket use is forbidden")

        monkeypatch.setattr(socket, "socket", forbidden)
        monkeypatch.setattr(socket, "create_connection", forbidden)
        monkeypatch.setattr(socket, "getaddrinfo", forbidden)
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)

    def test_gateway_performs_no_http_request(self, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("HTTP use is forbidden")

        monkeypatch.setattr(http.client.HTTPConnection, "connect", forbidden)
        monkeypatch.setattr(http.client.HTTPSConnection, "connect", forbidden)
        monkeypatch.setattr(urllib.request, "urlopen", forbidden)
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.hostname == HOST

    def test_gateway_does_not_follow_redirects(self, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("redirect following is forbidden")

        monkeypatch.setattr(http.client.HTTPSConnection, "request", forbidden)
        monkeypatch.setattr(urllib.request, "urlopen", forbidden)
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/redirect-target"
        )
        assert target.request_target == "/redirect-target"
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)

    def test_gateway_does_not_read_proxy_environment_variables(self, monkeypatch):
        class ForbiddenEnviron:
            def __getitem__(self, key):
                raise AssertionError("environment access is forbidden")

            def get(self, key, default=None):
                raise AssertionError("environment access is forbidden")

            def __contains__(self, key):
                raise AssertionError("environment access is forbidden")

            def __iter__(self):
                raise AssertionError("environment access is forbidden")

        with monkeypatch.context() as context:
            context.setattr(os, "environ", ForbiddenEnviron())
            target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
                AGENT, "https://api.example.com/v1"
            )
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)

    def test_proxy_environment_variables_do_not_change_the_result(self, monkeypatch):
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:8080")
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:8080")
        monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:1080")
        target = _gateway(resolver=FakeResolver([PUBLIC_V4])).authorize_url(
            AGENT, "https://api.example.com/v1"
        )
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)
        assert target.hostname == HOST

    def test_module_imports_only_standard_library_and_permission_model(self):
        tree = ast.parse(inspect.getsource(network_module))
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
        assert modules <= {
            "__future__",
            "ipaddress",
            "re",
            "socket",
            "collections.abc",
            "dataclasses",
            "datetime",
            "urllib.parse",
            "agent.permissions",
        }

    def test_module_contains_no_transport_or_environment_access(self):
        source = inspect.getsource(network_module)
        for forbidden in [
            "socket.socket",
            "create_connection",
            "urlopen",
            "HTTPConnection",
            "HTTPSConnection",
            "import requests",
            "import httpx",
            "requests.get",
            "httpx.Client",
            "subprocess",
            "os.environ",
            "getenv",
            "tool_registry",
            "ToolRegistry",
            "plugin",
            "Plugin",
        ]:
            assert forbidden not in source

    def test_no_tool_or_plugin_integration_is_introduced(self):
        assert not hasattr(network_module, "ToolRegistry")
        assert not hasattr(network_module, "Plugin")
        assert not hasattr(network_module, "ToolDescriptor")
        assert not hasattr(NetworkGateway, "execute")
        assert not hasattr(NetworkGateway, "request")
        assert not hasattr(NetworkGateway, "connect")

    def test_default_resolver_uses_stream_capable_standard_library_lookup(self, monkeypatch):
        recorded = {}

        def fake_getaddrinfo(hostname, port, *args, **kwargs):
            recorded["hostname"] = hostname
            recorded["port"] = port
            recorded["kwargs"] = kwargs
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_V4, 443)),
                (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (PUBLIC_V6, 443, 0, 0)),
            ]

        monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
        requirement = _requirement()
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(_grant(requirement),),
            clock=FakeClock(),
        )
        target = gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert recorded == {
            "hostname": f"{HOST}.",
            "port": 443,
            "kwargs": {"type": socket.SOCK_STREAM},
        }
        assert target.addresses == (
            ipaddress.IPv4Address(PUBLIC_V4),
            ipaddress.IPv6Address(PUBLIC_V6),
        )

    def test_default_resolver_absolute_lookup_keeps_canonical_hostname(self, monkeypatch):
        recorded = {}

        def fake_getaddrinfo(hostname, port, *args, **kwargs):
            recorded["hostname"] = hostname
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_V4, port))]

        monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
        requirement = _requirement()
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(_grant(requirement),),
            clock=FakeClock(),
        )
        target = gateway.authorize_url(AGENT, "https://API.Example.COM.:443/v1/status")
        assert recorded["hostname"] == f"{HOST}."
        assert target.hostname == HOST
        assert target.tls_server_hostname == HOST
        assert target.origin == ORIGIN
        assert target.request_target == "/v1/status"
        assert target.addresses == (ipaddress.IPv4Address(PUBLIC_V4),)

    def test_injected_resolver_receives_canonical_hostname_without_root_dot(self):
        resolver = FakeResolver([PUBLIC_V4])
        gateway = _gateway(resolver=resolver)
        gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert resolver.calls == [(HOST, 443)]

    def test_default_resolver_failure_is_safe(self, monkeypatch):
        def failing_getaddrinfo(*args, **kwargs):
            raise socket.gaierror("internal dns failure 10.9.8.7")

        monkeypatch.setattr(socket, "getaddrinfo", failing_getaddrinfo)
        requirement = _requirement()
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(_grant(requirement),),
            clock=FakeClock(),
        )
        with pytest.raises(NetworkResolutionError) as excinfo:
            gateway.authorize_url(AGENT, "https://api.example.com/v1")
        assert str(excinfo.value) == "network destination could not be resolved"
        assert "10.9.8.7" not in str(excinfo.value)

    def test_default_resolver_is_not_called_for_denied_request(self, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("DNS lookup must not happen before authorization")

        monkeypatch.setattr(socket, "getaddrinfo", forbidden)
        requirement = _requirement()
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(),
            clock=FakeClock(),
        )
        with pytest.raises(NetworkAuthorizationError):
            gateway.authorize_url(AGENT, "https://api.example.com/v1")

    def test_default_resolver_is_not_called_for_disallowed_destination(self, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("DNS lookup must not happen for a disallowed destination")

        monkeypatch.setattr(socket, "getaddrinfo", forbidden)
        requirement = _requirement()
        gateway = NetworkGateway(
            (_destination(),),
            policy=_policy(requirement),
            grants=(_grant(requirement),),
            clock=FakeClock(),
        )
        with pytest.raises(NetworkDestinationError):
            gateway.authorize_url(AGENT, "https://other.example.com/v1")
