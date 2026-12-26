"""Fail-closed Network Access Policy Gateway.

This module authorizes exact outbound HTTPS destinations for an Agent before any
network activity happens. It validates the requested URL, requires an exact match
against an explicitly configured destination allowlist, evaluates the existing
Permission Model (``network.connect`` on the exact ``network_destination`` scope),
resolves DNS only after authorization succeeds, rejects unsafe or mixed DNS
answers, and returns an immutable authorization artifact that pins the validated
IP addresses.

It is an application-level authorization boundary, not an OS-level firewall,
network namespace, proxy, or sandbox. It opens no sockets, performs no HTTP
requests, follows no redirects, and reads no proxy environment settings. A future
transport must connect only to the pinned addresses returned here and must
reauthorize every redirect target independently.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from agent.permissions import (
    AuthorizationDecision,
    PermissionGrant,
    PermissionPolicy,
    PermissionRequirement,
    PermissionScope,
    evaluate_permissions,
)

NETWORK_CONNECT = "network.connect"
NETWORK_SCOPE_KIND = "network_destination"
DEFAULT_HTTPS_PORT = 443

_MAX_HOSTNAME_LENGTH = 253
_MAX_SCOPE_VALUE_LENGTH = 255
_MAX_URL_LENGTH = 8192

_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_PORT_PATTERN = re.compile(r"^[1-9][0-9]{0,4}$")
_NUMERIC_HOST_PATTERN = re.compile(r"^(?:0x[0-9a-f]+|[0-9]+)$")
_FORBIDDEN_HOSTNAME_CHARACTERS = frozenset("/\\@:?#[]%*")


class NetworkError(Exception):
    """Base class for network gateway errors."""


class NetworkConfigurationError(NetworkError):
    """Raised when network gateway configuration is invalid."""


class NetworkDestinationError(NetworkError):
    """Raised when a destination or URL is invalid, unsupported, or not allowed."""


class NetworkAuthorizationError(NetworkError):
    """Raised when network access is not authorized."""


class NetworkResolutionError(NetworkError):
    """Raised when a destination cannot be resolved to safe addresses."""


def _canonicalize_hostname(hostname: object) -> str:
    """Return the canonical lowercase IDNA ASCII form of one DNS hostname."""
    if not isinstance(hostname, str) or not hostname:
        raise NetworkDestinationError("network destination hostname is invalid")
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in hostname):
        raise NetworkDestinationError("network destination hostname is invalid")
    if any(character.isspace() for character in hostname):
        raise NetworkDestinationError("network destination hostname is invalid")
    if any(character in _FORBIDDEN_HOSTNAME_CHARACTERS for character in hostname):
        raise NetworkDestinationError("network destination hostname is invalid")
    try:
        ascii_hostname = hostname.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        raise NetworkDestinationError("network destination hostname is invalid") from None
    if ascii_hostname.endswith("."):
        ascii_hostname = ascii_hostname[:-1]
    if not ascii_hostname or ascii_hostname.startswith(".") or ascii_hostname.endswith("."):
        raise NetworkDestinationError("network destination hostname is invalid")
    if len(ascii_hostname) > _MAX_HOSTNAME_LENGTH:
        raise NetworkDestinationError("network destination hostname is invalid")
    labels = ascii_hostname.split(".")
    if any(not _LABEL_PATTERN.fullmatch(label) for label in labels):
        raise NetworkDestinationError("network destination hostname is invalid")
    if labels[-1].isdigit():
        raise NetworkDestinationError("network destination hostname is invalid")
    if len(labels) == 1 and _NUMERIC_HOST_PATTERN.fullmatch(labels[0]):
        raise NetworkDestinationError("network destination hostname is invalid")
    try:
        ipaddress.ip_address(ascii_hostname)
    except ValueError:
        pass
    else:
        raise NetworkDestinationError("IP literal destinations are not supported")
    return ascii_hostname


@dataclass(frozen=True, slots=True, kw_only=True)
class NetworkDestination:
    """An immutable, validated exact HTTPS destination: scheme, hostname, and port."""

    scheme: str = "https"
    hostname: str
    port: int = DEFAULT_HTTPS_PORT

    def __post_init__(self) -> None:
        if not isinstance(self.scheme, str) or self.scheme.lower() != "https":
            raise NetworkDestinationError("only https destinations are supported")
        object.__setattr__(self, "scheme", "https")
        object.__setattr__(self, "hostname", _canonicalize_hostname(self.hostname))
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise NetworkDestinationError("network destination port is invalid")
        if not 1 <= self.port <= 65535:
            raise NetworkDestinationError("network destination port is invalid")
        if len(self.origin) > _MAX_SCOPE_VALUE_LENGTH:
            raise NetworkDestinationError("network destination is invalid")

    @property
    def origin(self) -> str:
        """Return the exact canonical origin used as the permission scope value."""
        return f"{self.scheme}://{self.hostname}:{self.port}"


def _is_safe_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True only for globally routable unicast addresses."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.scope_id is not None:
            return False
        mapped = address.ipv4_mapped
        if mapped is not None:
            return _is_safe_address(mapped)
        if address.is_site_local:
            return False
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        return False
    return bool(address.is_global)


@dataclass(frozen=True, slots=True)
class AuthorizedNetworkTarget:
    """Immutable authorization artifact with pinned, validated IP addresses."""

    scheme: str
    hostname: str
    port: int
    request_target: str
    addresses: tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]
    tls_server_hostname: str

    def __post_init__(self) -> None:
        if self.scheme != "https":
            raise NetworkDestinationError("authorized target is invalid")
        if not isinstance(self.hostname, str) or not self.hostname:
            raise NetworkDestinationError("authorized target is invalid")
        try:
            canonical_hostname = _canonicalize_hostname(self.hostname)
        except NetworkDestinationError:
            raise NetworkDestinationError("authorized target is invalid") from None
        if canonical_hostname != self.hostname:
            raise NetworkDestinationError("authorized target is invalid")
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise NetworkDestinationError("authorized target is invalid")
        if not 1 <= self.port <= 65535:
            raise NetworkDestinationError("authorized target is invalid")
        if not isinstance(self.request_target, str) or not self.request_target.startswith("/"):
            raise NetworkDestinationError("authorized target is invalid")
        if "#" in self.request_target or "\\" in self.request_target:
            raise NetworkDestinationError("authorized target is invalid")
        if any(
            ord(character) < 0x20 or ord(character) == 0x7F or character.isspace()
            for character in self.request_target
        ):
            raise NetworkDestinationError("authorized target is invalid")
        if not isinstance(self.addresses, tuple) or not self.addresses:
            raise NetworkDestinationError("authorized target is invalid")
        if any(
            not isinstance(address, (ipaddress.IPv4Address, ipaddress.IPv6Address))
            for address in self.addresses
        ):
            raise NetworkDestinationError("authorized target is invalid")
        if not all(_is_safe_address(address) for address in self.addresses):
            raise NetworkDestinationError("authorized target is invalid")
        if self.tls_server_hostname != self.hostname:
            raise NetworkDestinationError("authorized target is invalid")

    @property
    def destination(self) -> NetworkDestination:
        """Return the exact destination this authorization decision applies to."""
        return NetworkDestination(scheme=self.scheme, hostname=self.hostname, port=self.port)

    @property
    def origin(self) -> str:
        """Return the exact canonical origin this authorization decision applies to."""
        return f"{self.scheme}://{self.hostname}:{self.port}"


def _default_resolver(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve stream-capable addresses using the standard library only.

    The lookup uses an absolute (root-dot-qualified) DNS name so resolver search
    suffixes and ndots settings cannot redirect the query to a different name.
    """
    absolute_hostname = hostname if hostname.endswith(".") else f"{hostname}."
    infos = socket.getaddrinfo(absolute_hostname, port, type=socket.SOCK_STREAM)
    return tuple(str(info[4][0]) for info in infos)


def _parse_url(url: object) -> tuple[NetworkDestination, str]:
    """Validate one HTTPS URL and return its exact destination and request target."""
    if not isinstance(url, str) or not url or len(url) > _MAX_URL_LENGTH:
        raise NetworkDestinationError("network destination URL is invalid")
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in url):
        raise NetworkDestinationError("network destination URL is invalid")
    if any(character.isspace() for character in url):
        raise NetworkDestinationError("network destination URL is invalid")
    if "\\" in url:
        raise NetworkDestinationError("network destination URL is invalid")
    if "#" in url:
        raise NetworkDestinationError("URL fragments are not allowed")
    try:
        parts = urlsplit(url)
    except ValueError:
        raise NetworkDestinationError("network destination URL is invalid") from None
    if parts.scheme.lower() != "https":
        raise NetworkDestinationError("only https URLs are supported")
    netloc = parts.netloc
    if not netloc:
        raise NetworkDestinationError("URL hostname is missing")
    if "@" in netloc:
        raise NetworkDestinationError("URL userinfo is not allowed")
    if netloc.startswith("["):
        raise NetworkDestinationError("IP literal destinations are not supported")
    if ":" in netloc:
        host_part, _, port_part = netloc.rpartition(":")
        if ":" in host_part or not _PORT_PATTERN.fullmatch(port_part):
            raise NetworkDestinationError("network destination URL is invalid")
        port = int(port_part)
        if not 1 <= port <= 65535:
            raise NetworkDestinationError("network destination URL is invalid")
    else:
        host_part = netloc
        port = DEFAULT_HTTPS_PORT
    destination = NetworkDestination(scheme="https", hostname=host_part, port=port)
    path = parts.path or "/"
    if not path.startswith("/"):
        raise NetworkDestinationError("network destination URL is invalid")
    request_target = f"{path}?{parts.query}" if parts.query else path
    return destination, request_target


class NetworkGateway:
    """Authorize exact HTTPS destinations and pin their validated IP addresses."""

    def __init__(
        self,
        destinations: Iterable[NetworkDestination],
        *,
        policy: PermissionPolicy,
        grants: Iterable[PermissionGrant] = (),
        resolver: Callable[[str, int], Iterable[str]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if isinstance(destinations, (str, bytes)) or not isinstance(destinations, Iterable):
            raise NetworkConfigurationError("network destination configuration is invalid")
        configured: list[NetworkDestination] = []
        seen: set[NetworkDestination] = set()
        for destination in destinations:
            if not isinstance(destination, NetworkDestination):
                raise NetworkConfigurationError("network destination configuration is invalid")
            if destination in seen:
                raise NetworkConfigurationError("duplicate network destination")
            seen.add(destination)
            configured.append(destination)
        if not configured:
            raise NetworkConfigurationError("at least one network destination is required")
        if not isinstance(policy, PermissionPolicy):
            raise NetworkConfigurationError("network policy configuration is invalid")
        if isinstance(grants, (str, bytes)) or not isinstance(grants, Iterable):
            raise NetworkConfigurationError("network grant configuration is invalid")
        grant_tuple = tuple(grants)
        if any(not isinstance(grant, PermissionGrant) for grant in grant_tuple):
            raise NetworkConfigurationError("network grant configuration is invalid")
        if resolver is not None and not callable(resolver):
            raise NetworkConfigurationError("network resolver configuration is invalid")
        if clock is not None and not callable(clock):
            raise NetworkConfigurationError("network clock configuration is invalid")
        self._destinations = tuple(configured)
        self._destination_set = frozenset(configured)
        self._policy = policy
        self._grants = grant_tuple
        self._resolver = resolver if resolver is not None else _default_resolver
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    @property
    def destinations(self) -> tuple[NetworkDestination, ...]:
        """Return the configured destinations in configuration order."""
        return self._destinations

    def authorize_url(self, agent_id: str, url: str) -> AuthorizedNetworkTarget:
        """Authorize one exact HTTPS URL and return its pinned target."""
        try:
            destination, request_target = _parse_url(url)
            if destination not in self._destination_set:
                raise NetworkDestinationError("network destination is not allowed")
            self._authorize(agent_id, destination)
            addresses = self._resolve(destination)
            return AuthorizedNetworkTarget(
                scheme=destination.scheme,
                hostname=destination.hostname,
                port=destination.port,
                request_target=request_target,
                addresses=addresses,
                tls_server_hostname=destination.hostname,
            )
        except NetworkError:
            raise
        except Exception:
            raise NetworkAuthorizationError("network access is not authorized") from None

    def _authorize(self, agent_id: object, destination: NetworkDestination) -> None:
        try:
            now = self._clock()
            if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
                raise NetworkAuthorizationError("network access is not authorized")
            requirement = PermissionRequirement(
                NETWORK_CONNECT,
                PermissionScope(NETWORK_SCOPE_KIND, destination.origin),
            )
            decision = evaluate_permissions(
                agent_id=agent_id,  # type: ignore[arg-type]
                requirements=(requirement,),
                grants=self._grants,
                policy=self._policy,
                now=now,
            )
        except NetworkAuthorizationError:
            raise
        except Exception:
            raise NetworkAuthorizationError("network access is not authorized") from None
        if not isinstance(decision, AuthorizationDecision) or not decision.allowed:
            raise NetworkAuthorizationError("network access is not authorized")

    def _resolve(
        self, destination: NetworkDestination
    ) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]:
        try:
            raw = self._resolver(destination.hostname, destination.port)
        except Exception:
            raise NetworkResolutionError("network destination could not be resolved") from None
        if raw is None or isinstance(raw, (str, bytes)):
            raise NetworkResolutionError("network destination could not be resolved")
        try:
            items = tuple(raw)
        except Exception:
            raise NetworkResolutionError("network destination could not be resolved") from None
        if not items:
            raise NetworkResolutionError("network destination could not be resolved")
        addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
        for item in items:
            if not isinstance(item, str):
                raise NetworkResolutionError("network destination could not be resolved")
            try:
                address = ipaddress.ip_address(item)
            except ValueError:
                raise NetworkResolutionError("network destination could not be resolved") from None
            if not _is_safe_address(address):
                raise NetworkResolutionError("network destination resolved to a disallowed address")
            addresses.append(address)
        return tuple(sorted(set(addresses), key=lambda item: (item.version, int(item))))
