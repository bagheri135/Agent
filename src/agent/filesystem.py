"""Controlled Filesystem Access Gateway.

This module restricts filesystem operations to explicitly configured roots and
requires operation-specific authorization through the existing Permission Model
before any filesystem access happens. It is an application-level access boundary,
not OS-level sandboxing or process isolation.
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

from agent.permissions import (
    AuthorizationDecision,
    PermissionGrant,
    PermissionModelError,
    PermissionPolicy,
    PermissionRequirement,
    PermissionScope,
    evaluate_permissions,
)

FILESYSTEM_READ = "filesystem.read"
FILESYSTEM_LIST = "filesystem.list"
FILESYSTEM_WRITE = "filesystem.write"
FILESYSTEM_MKDIR = "filesystem.mkdir"
FILESYSTEM_PERMISSION_IDS = (FILESYSTEM_READ, FILESYSTEM_LIST, FILESYSTEM_WRITE, FILESYSTEM_MKDIR)
FILESYSTEM_SCOPE_KIND = "filesystem_root"

_ROOT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_MAX_ROOT_ID_LENGTH = 64
_MAX_PATH_LENGTH = 4096
_MAX_COMPONENT_LENGTH = 255
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{index}" for index in range(1, 10)),
        *(f"lpt{index}" for index in range(1, 10)),
    }
)
_INVALID_COMPONENT_CHARACTERS = frozenset('<>:"|?*')


class FilesystemError(Exception):
    """Base class for filesystem gateway errors."""


class FilesystemRootError(FilesystemError):
    """Raised when a filesystem root configuration is invalid."""


class FilesystemRootNotFoundError(FilesystemRootError):
    """Raised when a request selects a root that is not configured."""


class FilesystemPathError(FilesystemError):
    """Raised when a relative path is invalid or unsafe."""


class FilesystemAuthorizationError(FilesystemError):
    """Raised when an operation is not authorized."""


class FilesystemOperationError(FilesystemError):
    """Raised when an authorized filesystem operation fails."""


def _is_link_like(path: Path, status: os.stat_result) -> bool:
    if stat.S_ISLNK(status.st_mode):
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if callable(is_junction) and is_junction(path):
        return True
    attributes = getattr(status, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse_flag and attributes & reparse_flag)


@dataclass(frozen=True, slots=True)
class FilesystemRoot:
    """An immutable, validated filesystem root that operations are confined to."""

    root_id: str
    path: Path

    def __post_init__(self) -> None:
        if (
            not isinstance(self.root_id, str)
            or len(self.root_id) > _MAX_ROOT_ID_LENGTH
            or not _ROOT_ID_PATTERN.fullmatch(self.root_id)
        ):
            raise FilesystemRootError("filesystem root identifier is invalid")
        if not isinstance(self.path, (str, os.PathLike)):
            raise FilesystemRootError("filesystem root path is invalid")
        candidate = Path(self.path)
        if not candidate.is_absolute():
            raise FilesystemRootError("filesystem root path must be absolute")
        try:
            status = os.lstat(candidate)
        except OSError:
            raise FilesystemRootError("filesystem root path is not accessible") from None
        if _is_link_like(candidate, status):
            raise FilesystemRootError("filesystem root path must not be a link")
        if not stat.S_ISDIR(status.st_mode):
            raise FilesystemRootError("filesystem root path must be a directory")
        canonical = Path(os.path.realpath(candidate))
        try:
            canonical_status = os.lstat(canonical)
        except OSError:
            raise FilesystemRootError("filesystem root path is not accessible") from None
        if _is_link_like(canonical, canonical_status) or not stat.S_ISDIR(canonical_status.st_mode):
            raise FilesystemRootError("filesystem root path must be a directory")
        object.__setattr__(self, "path", canonical)


def _validate_relative_path(relative_path: object, *, allow_root: bool) -> tuple[str, ...]:
    if not isinstance(relative_path, str):
        raise FilesystemPathError("relative path must be a string")
    if "\x00" in relative_path:
        raise FilesystemPathError("relative path is invalid")
    if len(relative_path) > _MAX_PATH_LENGTH:
        raise FilesystemPathError("relative path is too long")
    if relative_path in {"", "."}:
        if allow_root:
            return ()
        raise FilesystemPathError("relative path must not be empty")
    normalized = relative_path.replace("\\", "/")
    if normalized.startswith("/"):
        raise FilesystemPathError("relative path must not be absolute")
    if re.match(r"^[A-Za-z]:", normalized):
        raise FilesystemPathError("relative path must not contain a drive")
    components = normalized.split("/")
    validated: list[str] = []
    for component in components:
        if component in {"", ".", ".."}:
            raise FilesystemPathError("relative path contains an invalid component")
        if len(component) > _MAX_COMPONENT_LENGTH:
            raise FilesystemPathError("relative path component is too long")
        if any(ord(character) < 32 for character in component):
            raise FilesystemPathError("relative path contains control characters")
        if any(character in _INVALID_COMPONENT_CHARACTERS for character in component):
            raise FilesystemPathError("relative path contains invalid characters")
        if component.endswith((" ", ".")):
            raise FilesystemPathError("relative path component is malformed")
        stem = component.split(".", 1)[0].casefold()
        if stem in _WINDOWS_RESERVED_NAMES:
            raise FilesystemPathError("relative path contains a reserved name")
        validated.append(component)
    return tuple(validated)


def _check_no_links(root_path: Path, components: tuple[str, ...]) -> Path:
    """Reject any existing path component that is a symlink or reparse point."""
    current = root_path
    missing = False
    for component in components:
        current = current / component
        if missing:
            continue
        try:
            status = os.lstat(current)
        except FileNotFoundError:
            missing = True
            continue
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if _is_link_like(current, status):
            raise FilesystemPathError("path traverses a link")
    return current


def _ensure_within_root(root_path: Path, target: Path) -> None:
    resolved = Path(os.path.realpath(target))
    if resolved != root_path and root_path not in resolved.parents:
        raise FilesystemPathError("path resolves outside the filesystem root")


class FilesystemGateway:
    """Authorize and execute filesystem operations inside configured roots."""

    def __init__(
        self,
        roots: Iterable[FilesystemRoot],
        *,
        policy: PermissionPolicy,
        grants: Iterable[PermissionGrant] = (),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        configured: dict[str, FilesystemRoot] = {}
        for root in roots:
            if not isinstance(root, FilesystemRoot):
                raise FilesystemRootError("filesystem root configuration is invalid")
            if root.root_id in configured:
                raise FilesystemRootError("duplicate filesystem root identifier")
            configured[root.root_id] = root
        self._roots = MappingProxyType(configured)
        self._policy = policy
        self._grants = tuple(grants)
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    @property
    def root_ids(self) -> tuple[str, ...]:
        """Return the configured root identifiers in configuration order."""
        return tuple(self._roots)

    def _authorize(self, agent_id: object, root_id: object, permission_id: str) -> FilesystemRoot:
        root = self._roots.get(root_id) if isinstance(root_id, str) else None
        if root is None:
            raise FilesystemRootNotFoundError("filesystem root is not configured")
        try:
            now = self._clock()
        except Exception:
            raise FilesystemAuthorizationError("filesystem access is not authorized") from None
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise FilesystemAuthorizationError("filesystem access is not authorized")
        try:
            requirement = PermissionRequirement(
                permission_id,
                PermissionScope(FILESYSTEM_SCOPE_KIND, root.root_id),
            )
            decision = evaluate_permissions(
                agent_id=agent_id,  # type: ignore[arg-type]
                requirements=(requirement,),
                grants=self._grants,
                policy=self._policy,
                now=now,
            )
        except (PermissionModelError, TypeError, ValueError):
            raise FilesystemAuthorizationError("filesystem access is not authorized") from None
        except Exception:
            raise FilesystemAuthorizationError("filesystem access is not authorized") from None
        if not isinstance(decision, AuthorizationDecision) or not decision.allowed:
            raise FilesystemAuthorizationError("filesystem access is not authorized")
        return root

    def read_file(self, agent_id: str, root_id: str, relative_path: str) -> bytes:
        """Read one regular file inside the selected root."""
        root = self._authorize(agent_id, root_id, FILESYSTEM_READ)
        components = _validate_relative_path(relative_path, allow_root=False)
        target = _check_no_links(root.path, components)
        _ensure_within_root(root.path, target)
        try:
            status = os.lstat(target)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if _is_link_like(target, status):
            raise FilesystemPathError("path traverses a link")
        if not stat.S_ISREG(status.st_mode):
            raise FilesystemOperationError("target is not a regular file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(target, flags)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                raise FilesystemOperationError("target is not a regular file")
            with os.fdopen(descriptor, "rb") as handle:
                descriptor = -1
                return handle.read()
        except FilesystemOperationError:
            raise
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    def list_directory(self, agent_id: str, root_id: str, relative_path: str) -> list[str]:
        """List entry names of one directory inside the selected root."""
        root = self._authorize(agent_id, root_id, FILESYSTEM_LIST)
        components = _validate_relative_path(relative_path, allow_root=True)
        target = _check_no_links(root.path, components)
        _ensure_within_root(root.path, target)
        try:
            status = os.lstat(target)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if _is_link_like(target, status):
            raise FilesystemPathError("path traverses a link")
        if not stat.S_ISDIR(status.st_mode):
            raise FilesystemOperationError("target is not a directory")
        names: list[str] = []
        try:
            with os.scandir(target) as entries:
                for entry in entries:
                    try:
                        entry_status = entry.stat(follow_symlinks=False)
                    except OSError:
                        raise FilesystemOperationError("filesystem operation failed") from None
                    if _is_link_like(Path(entry.path), entry_status):
                        continue
                    names.append(entry.name)
        except FilesystemOperationError:
            raise
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        return sorted(names)

    def write_file(
        self,
        agent_id: str,
        root_id: str,
        relative_path: str,
        content: bytes,
        *,
        overwrite: bool = False,
    ) -> None:
        """Write one regular file inside the selected root.

        Existing files are replaced only when ``overwrite=True``; otherwise an
        existing target is rejected and its content is left unchanged.
        """
        root = self._authorize(agent_id, root_id, FILESYSTEM_WRITE)
        if not isinstance(content, bytes):
            raise FilesystemOperationError("file content must be bytes")
        if not isinstance(overwrite, bool):
            raise FilesystemOperationError("overwrite must be a boolean")
        components = _validate_relative_path(relative_path, allow_root=False)
        target = _check_no_links(root.path, components)
        _ensure_within_root(root.path, target)
        parent = target.parent
        try:
            parent_status = os.lstat(parent)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if _is_link_like(parent, parent_status) or not stat.S_ISDIR(parent_status.st_mode):
            raise FilesystemOperationError("parent directory is not available")
        try:
            existing = os.lstat(target)
        except FileNotFoundError:
            existing = None
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if existing is not None:
            if _is_link_like(target, existing):
                raise FilesystemPathError("path traverses a link")
            if not stat.S_ISREG(existing.st_mode):
                raise FilesystemOperationError("target is not a regular file")
            if not overwrite:
                raise FilesystemOperationError("target already exists")
        flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        flags |= os.O_TRUNC if existing is not None else os.O_EXCL
        try:
            descriptor = os.open(target, flags, 0o600)
        except FileExistsError:
            raise FilesystemOperationError("target already exists") from None
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                raise FilesystemOperationError("target is not a regular file")
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(content)
        except FilesystemOperationError:
            raise
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    def create_directory(self, agent_id: str, root_id: str, relative_path: str) -> None:
        """Create exactly one directory level inside the selected root."""
        root = self._authorize(agent_id, root_id, FILESYSTEM_MKDIR)
        components = _validate_relative_path(relative_path, allow_root=False)
        target = _check_no_links(root.path, components)
        _ensure_within_root(root.path, target)
        parent = target.parent
        try:
            parent_status = os.lstat(parent)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if _is_link_like(parent, parent_status) or not stat.S_ISDIR(parent_status.st_mode):
            raise FilesystemOperationError("parent directory is not available")
        try:
            os.lstat(target)
        except FileNotFoundError:
            pass
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        else:
            raise FilesystemOperationError("target already exists")
        try:
            os.mkdir(target)
        except FileExistsError:
            raise FilesystemOperationError("target already exists") from None
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
