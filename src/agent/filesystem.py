"""Controlled Filesystem Access Gateway.

This module restricts filesystem operations to explicitly configured roots and
requires operation-specific authorization through the existing Permission Model
before any filesystem access happens. It is an application-level access boundary,
not OS-level sandboxing or process isolation.

On platforms that expose descriptor-relative filesystem primitives (POSIX
``dir_fd`` operations with ``O_NOFOLLOW`` and ``O_DIRECTORY``), every path
component is opened relative to an already-open parent directory descriptor, so
intermediate components cannot be redirected by a concurrent symlink swap. On
platforms without those primitives the gateway fails closed for every operation
instead of falling back to a weaker path-based implementation.
"""

from __future__ import annotations

import errno
import os
import re
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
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


def _detect_descriptor_support() -> bool:
    return (
        os.open in os.supports_dir_fd
        and os.mkdir in os.supports_dir_fd
        and os.lstat in os.supports_dir_fd
        and os.listdir in os.supports_fd
        and hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
    )


_SUPPORTS_DIR_FD = _detect_descriptor_support()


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


class FilesystemUnsupportedPlatformError(FilesystemOperationError):
    """Raised when the platform cannot enforce the required filesystem boundary."""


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
    device: int = field(init=False, repr=False, compare=False)
    inode: int = field(init=False, repr=False, compare=False)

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
        object.__setattr__(self, "device", canonical_status.st_dev)
        object.__setattr__(self, "inode", canonical_status.st_ino)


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


def _require_platform() -> None:
    if not _SUPPORTS_DIR_FD:
        raise FilesystemUnsupportedPlatformError(
            "filesystem operations are not supported on this platform"
        )


def _open_root_fd(root: FilesystemRoot) -> int:
    """Open the configured root descriptor-relative from the filesystem root."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        raise FilesystemOperationError("filesystem operation failed") from None
    try:
        for component in root.path.parts[1:]:
            try:
                status = os.lstat(component, dir_fd=descriptor)
            except OSError:
                raise FilesystemOperationError("filesystem operation failed") from None
            if stat.S_ISLNK(status.st_mode):
                raise FilesystemPathError("path traverses a link")
            try:
                next_descriptor = os.open(component, flags, dir_fd=descriptor)
            except OSError as error:
                if error.errno == errno.ELOOP:
                    raise FilesystemPathError("path traverses a link") from None
                if error.errno == errno.ENOTDIR:
                    raise FilesystemOperationError("filesystem root is not available") from None
                raise FilesystemOperationError("filesystem operation failed") from None
            os.close(descriptor)
            descriptor = next_descriptor
        try:
            opened = os.fstat(descriptor)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if opened.st_dev != root.device or opened.st_ino != root.inode:
            raise FilesystemOperationError("filesystem root identity does not match configuration")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_parent_fd(root: FilesystemRoot, components: tuple[str, ...]) -> tuple[int, str]:
    """Open the target's parent directory relative to the root descriptor."""
    descriptor = _open_root_fd(root)
    try:
        for component in components[:-1]:
            try:
                status = os.lstat(component, dir_fd=descriptor)
            except OSError:
                raise FilesystemOperationError("filesystem operation failed") from None
            if stat.S_ISLNK(status.st_mode):
                raise FilesystemPathError("path traverses a link")
            try:
                next_descriptor = os.open(
                    component,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
            except OSError as error:
                if error.errno == errno.ELOOP:
                    raise FilesystemPathError("path traverses a link") from None
                if error.errno == errno.ENOTDIR:
                    raise FilesystemOperationError("parent directory is not available") from None
                raise FilesystemOperationError("filesystem operation failed") from None
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor, components[-1]
    except BaseException:
        os.close(descriptor)
        raise


def _open_directory_fd(root: FilesystemRoot, components: tuple[str, ...]) -> int:
    if not components:
        return _open_root_fd(root)
    parent_descriptor, name = _open_parent_fd(root, components)
    try:
        try:
            status = os.lstat(name, dir_fd=parent_descriptor)
        except OSError:
            raise FilesystemOperationError("filesystem operation failed") from None
        if stat.S_ISLNK(status.st_mode):
            raise FilesystemPathError("path traverses a link")
        try:
            return os.open(
                name,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=parent_descriptor,
            )
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise FilesystemPathError("path traverses a link") from None
            if error.errno == errno.ENOTDIR:
                raise FilesystemOperationError("target is not a directory") from None
            raise FilesystemOperationError("filesystem operation failed") from None
    finally:
        os.close(parent_descriptor)


def _create_new_file(parent_descriptor: int, name: str) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        return os.open(name, flags, 0o600, dir_fd=parent_descriptor)
    except FileExistsError:
        raise FilesystemOperationError("target already exists") from None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise FilesystemPathError("path traverses a link") from None
        raise FilesystemOperationError("filesystem operation failed") from None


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
        _require_platform()
        parent_descriptor, name = _open_parent_fd(root, components)
        try:
            try:
                descriptor = os.open(
                    name,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=parent_descriptor,
                )
            except OSError as error:
                if error.errno == errno.ELOOP:
                    raise FilesystemPathError("path traverses a link") from None
                if error.errno == errno.EISDIR:
                    raise FilesystemOperationError("target is not a regular file") from None
                raise FilesystemOperationError("filesystem operation failed") from None
            try:
                status = os.fstat(descriptor)
                if not stat.S_ISREG(status.st_mode):
                    raise FilesystemOperationError("target is not a regular file")
                with os.fdopen(descriptor, "rb") as handle:
                    descriptor = -1
                    return handle.read()
            finally:
                if descriptor >= 0:
                    os.close(descriptor)
        finally:
            os.close(parent_descriptor)

    def list_directory(self, agent_id: str, root_id: str, relative_path: str) -> list[str]:
        """List entry names of one directory inside the selected root."""
        root = self._authorize(agent_id, root_id, FILESYSTEM_LIST)
        components = _validate_relative_path(relative_path, allow_root=True)
        _require_platform()
        descriptor = _open_directory_fd(root, components)
        try:
            names: list[str] = []
            try:
                entries = os.listdir(descriptor)
            except OSError:
                raise FilesystemOperationError("filesystem operation failed") from None
            for entry in entries:
                try:
                    status = os.lstat(entry, dir_fd=descriptor)
                except OSError:
                    raise FilesystemOperationError("filesystem operation failed") from None
                if stat.S_ISLNK(status.st_mode):
                    continue
                names.append(entry)
            return sorted(names)
        finally:
            os.close(descriptor)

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
        existing target is rejected and its content is left unchanged. An
        existing target with more than one hard link is rejected before any
        truncation, so an alias outside the root is never modified.
        """
        root = self._authorize(agent_id, root_id, FILESYSTEM_WRITE)
        if not isinstance(content, bytes):
            raise FilesystemOperationError("file content must be bytes")
        if not isinstance(overwrite, bool):
            raise FilesystemOperationError("overwrite must be a boolean")
        components = _validate_relative_path(relative_path, allow_root=False)
        _require_platform()
        parent_descriptor, name = _open_parent_fd(root, components)
        try:
            if overwrite:
                try:
                    descriptor = os.open(
                        name,
                        os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                        dir_fd=parent_descriptor,
                    )
                except FileNotFoundError:
                    descriptor = _create_new_file(parent_descriptor, name)
                except OSError as error:
                    if error.errno == errno.ELOOP:
                        raise FilesystemPathError("path traverses a link") from None
                    if error.errno == errno.EISDIR:
                        raise FilesystemOperationError("target is not a regular file") from None
                    raise FilesystemOperationError("filesystem operation failed") from None
                else:
                    status = os.fstat(descriptor)
                    if not stat.S_ISREG(status.st_mode):
                        os.close(descriptor)
                        raise FilesystemOperationError("target is not a regular file")
                    if status.st_nlink > 1:
                        os.close(descriptor)
                        raise FilesystemOperationError("target has multiple hard links")
                    try:
                        os.ftruncate(descriptor, 0)
                    except OSError:
                        os.close(descriptor)
                        raise FilesystemOperationError("filesystem operation failed") from None
            else:
                descriptor = _create_new_file(parent_descriptor, name)
            try:
                status = os.fstat(descriptor)
                if not stat.S_ISREG(status.st_mode):
                    raise FilesystemOperationError("target is not a regular file")
                with os.fdopen(descriptor, "wb") as handle:
                    descriptor = -1
                    handle.write(content)
            finally:
                if descriptor >= 0:
                    os.close(descriptor)
        finally:
            os.close(parent_descriptor)

    def create_directory(self, agent_id: str, root_id: str, relative_path: str) -> None:
        """Create exactly one directory level inside the selected root."""
        root = self._authorize(agent_id, root_id, FILESYSTEM_MKDIR)
        components = _validate_relative_path(relative_path, allow_root=False)
        _require_platform()
        parent_descriptor, name = _open_parent_fd(root, components)
        try:
            try:
                os.mkdir(name, 0o700, dir_fd=parent_descriptor)
            except FileExistsError:
                raise FilesystemOperationError("target already exists") from None
            except OSError:
                raise FilesystemOperationError("filesystem operation failed") from None
        finally:
            os.close(parent_descriptor)
