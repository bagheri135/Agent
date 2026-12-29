"""Plugin Marketplace catalog, publisher verification, and package signing (Phase 14)."""

from __future__ import annotations

import hashlib
import hmac
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agent.plugins import ExtensionType, PluginManifest, parse_semver


class MarketplaceError(RuntimeError):
    """Base error for Plugin Marketplace operations."""


class MarketplaceSecurityError(MarketplaceError):
    """Raised when signature verification or publisher verification fails."""


def compute_package_digest(package_bytes: bytes) -> str:
    """Return the SHA-256 hex digest for a plugin package archive."""
    return hashlib.sha256(package_bytes).hexdigest()


def sign_plugin_package(package_bytes: bytes, signing_key: str) -> str:
    """Create an HMAC-SHA256 signature for a plugin package."""
    if not signing_key:
        raise ValueError("signing_key must not be empty.")
    return hmac.new(
        signing_key.encode("utf-8"),
        package_bytes,
        hashlib.sha256,
    ).hexdigest()


def verify_plugin_signature(
    package_bytes: bytes,
    signature_hex: str,
    signing_key: str,
) -> bool:
    """Constant-time verification of a plugin package HMAC-SHA256 signature."""
    if not signing_key or not signature_hex:
        return False
    expected = sign_plugin_package(package_bytes, signing_key)
    return hmac.compare_digest(expected, signature_hex.strip().lower())


@dataclass(frozen=True, slots=True)
class MarketplaceEntry:
    """One published plugin release in the marketplace catalog."""

    manifest: PluginManifest
    publisher: str
    verified_publisher: bool
    package_digest_sha256: str
    signature_hex: str
    summary: str = ""
    tags: tuple[str, ...] = ()
    published_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.manifest.plugin_id,
            "name": self.manifest.name,
            "version": self.manifest.version,
            "extension_types": list(self.manifest.extension_types),
            "publisher": self.publisher,
            "verified_publisher": self.verified_publisher,
            "package_digest_sha256": self.package_digest_sha256,
            "summary": self.summary,
            "tags": list(self.tags),
            "published_at": self.published_at.isoformat(),
        }


class PluginMarketplace:
    """Public plugin catalog with signature checks, publisher trust, and version management."""

    def __init__(self, *, trusted_publishers: Sequence[str] = ()) -> None:
        self._lock = threading.Lock()
        self._trusted_publishers: set[str] = {p.strip().lower() for p in trusted_publishers}
        self._releases: dict[tuple[str, str], MarketplaceEntry] = {}

    def verify_publisher(self, publisher: str) -> None:
        with self._lock:
            self._trusted_publishers.add(publisher.strip().lower())

    def is_verified_publisher(self, publisher: str) -> bool:
        with self._lock:
            return publisher.strip().lower() in self._trusted_publishers

    def publish(
        self,
        *,
        manifest: PluginManifest,
        publisher: str,
        package_bytes: bytes,
        signature_hex: str,
        signing_key: str,
        summary: str = "",
        tags: Sequence[str] = (),
        require_verified_publisher: bool = False,
    ) -> MarketplaceEntry:
        clean_pub = publisher.strip()
        if not clean_pub:
            raise MarketplaceError("Publisher name must not be empty.")
        if not verify_plugin_signature(package_bytes, signature_hex, signing_key):
            raise MarketplaceSecurityError(
                f"Invalid package signature for '{manifest.plugin_id}' v{manifest.version}."
            )
        verified = self.is_verified_publisher(clean_pub)
        if require_verified_publisher and not verified:
            raise MarketplaceSecurityError(
                f"Publisher '{clean_pub}' is not verified."
            )

        key = (manifest.plugin_id, manifest.version)
        entry = MarketplaceEntry(
            manifest=manifest,
            publisher=clean_pub,
            verified_publisher=verified,
            package_digest_sha256=compute_package_digest(package_bytes),
            signature_hex=signature_hex.strip().lower(),
            summary=summary,
            tags=tuple(t.strip().lower() for t in tags if t.strip()),
        )
        with self._lock:
            if key in self._releases:
                raise MarketplaceError(
                    f"Release '{manifest.plugin_id}' v{manifest.version} already published."
                )
            self._releases[key] = entry
        return entry

    def search(
        self,
        *,
        query: str = "",
        extension_type: ExtensionType | None = None,
        verified_only: bool = False,
    ) -> list[MarketplaceEntry]:
        q = query.strip().lower()
        with self._lock:
            items = list(self._releases.values())
        results: list[MarketplaceEntry] = []
        for entry in items:
            if verified_only and not entry.verified_publisher:
                continue
            if extension_type is not None and extension_type not in entry.manifest.extension_types:
                continue
            if q:
                haystack = " ".join(
                    [
                        entry.manifest.plugin_id,
                        entry.manifest.name,
                        entry.summary,
                        entry.publisher,
                        *entry.tags,
                    ]
                ).lower()
                if q not in haystack:
                    continue
            results.append(entry)
        results.sort(
            key=lambda e: (e.manifest.plugin_id, parse_semver(e.manifest.version)),
            reverse=True,
        )
        return results

    def list_versions(self, plugin_id: str) -> list[str]:
        with self._lock:
            versions = [
                e.manifest.version
                for e in self._releases.values()
                if e.manifest.plugin_id == plugin_id
            ]
        versions.sort(key=parse_semver, reverse=True)
        return versions
