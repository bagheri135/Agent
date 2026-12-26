"""Fail-Closed OS-Enforced Sandbox for Untrusted Code.

This module provides an execution boundary for untrusted code and plugins. It
validates an immutable sandbox policy and execution request, requires an
OS-level isolation backend, establishes isolation before any untrusted
instruction runs, enforces wall-clock, CPU, memory, process, file-size and
output limits, terminates the complete process tree on timeout, cancellation
or failure, and returns a bounded structured result.

The only production backend in this task is the Linux Bubblewrap backend. It
uses Linux namespaces (user, mount, PID, network, IPC, UTS), a read-only
runtime root filesystem, isolated ephemeral writable storage, a minimal device
and proc filesystem, dropped capabilities, a non-root sandbox UID,
no-new-privileges, and operating-system resource limits. Platforms without an
implemented and validated backend fail closed: the default backend on
non-Linux platforms refuses every execution and never falls back to an
ordinary subprocess.

The runtime root is canonicalized and validated at policy construction
(ownership, permissions, required mount points), its filesystem identity is
pinned, and the validated directory is opened once and bound into the sandbox
by descriptor so Bubblewrap binds the same directory object that was checked.

Backend trust boundary: ``SandboxBackend`` implementations are trusted code.
Injecting a backend into ``SandboxRunner`` is a trusted configuration
decision; an untrusted ``SandboxRequest`` cannot select or influence the
backend. Test-only backends (such as host-command backends used in unit
tests) do not provide isolation and must never be used in production;
production code must use the verified default backend or an explicitly
reviewed real isolation backend.

This is a capability boundary only. It is not wired into the Agent Runtime,
Worker, Dispatch, Tool Registry, Plugin loader, Network Gateway, Filesystem
Gateway, SecretStore, approval or audit. A container/namespace sandbox is not
a virtual machine and does not eliminate kernel or runtime vulnerabilities.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

SANDBOX_BACKEND_BUBBLEWRAP = "bubblewrap"
SANDBOX_BACKEND_UNSUPPORTED = "unsupported"
SANDBOX_WORK_DIRECTORY = "/work"
SANDBOX_TMP_DIRECTORY = "/tmp"
SANDBOX_RUNTIME_MOUNT_POINTS = ("proc", "dev", "tmp", "work")
SANDBOX_UID = 65534
SANDBOX_GID = 65534
SANDBOX_HOSTNAME = "sandbox"
SANDBOX_MIN_BUBBLEWRAP_VERSION = (0, 8, 0)

_MAX_WALL_TIME_SECONDS = 3600.0
_MAX_CPU_SECONDS = 3600
_MIN_MEMORY_BYTES = 64 * 1024 * 1024
_MAX_MEMORY_BYTES = 64 * 1024 * 1024 * 1024
_MIN_PROCESSES = 2
_MAX_PROCESSES = 4096
_MIN_OPEN_FILES = 32
_MAX_OPEN_FILES = 65536
_MIN_FILE_SIZE_BYTES = 1
_MAX_FILE_SIZE_BYTES = 4 * 1024 * 1024 * 1024
_MIN_OUTPUT_BYTES = 1
_MAX_OUTPUT_BYTES = 64 * 1024 * 1024
_MAX_INPUT_BYTES = 64 * 1024 * 1024
_MAX_INPUT_FILES = 256
_MAX_INPUT_FILE_BYTES = 64 * 1024 * 1024
_MIN_WRITABLE_BYTES = 4096
_MAX_WRITABLE_BYTES = 1024 * 1024 * 1024
_MAX_ARGUMENTS = 256
_MAX_ARGUMENT_LENGTH = 4096
_MAX_ENVIRONMENT_VARIABLES = 32
_MAX_ENVIRONMENT_VALUE_LENGTH = 4096
_MAX_COMMAND_LENGTH = 4096
_MAX_INPUT_FILE_NAME_LENGTH = 128

_COMMAND_PATTERN = re.compile(r"^/[A-Za-z0-9._+/-]+$")
_ENVIRONMENT_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INPUT_FILE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_BUBBLEWRAP_VERSION_PATTERN = re.compile(r"bubblewrap\s+(\d+)\.(\d+)\.(\d+)")

_FORBIDDEN_ENVIRONMENT_NAMES = frozenset(
    {
        "BASH_ENV",
        "BASHOPTS",
        "ENV",
        "GCONV_PATH",
        "GLIBC_TUNABLES",
        "HOSTALIASES",
        "IFS",
        "LOCALDOMAIN",
        "PS4",
        "RES_OPTIONS",
        "SHELLOPTS",
    }
)
_FORBIDDEN_ENVIRONMENT_PREFIXES = (
    "BASH_FUNC_",
    "JAVA_",
    "LD_",
    "NODE_",
    "PERL",
    "PYTHON",
    "RUBY",
)

_BASH_LIMIT_WRAPPER = (
    'ulimit -u "$1" 2>/dev/null || '
    '{ echo "agent-sandbox: limit setup failed" >&2; exit 125; }; '
    'shift; exec "$@"'
)
_LIMIT_FAILURE_MARKER = b"agent-sandbox: limit setup failed"
_PRPLIMIT_FAILURE_PREFIX = b"prlimit:"

_PROBE_SCRIPT = (
    "grep -q '^NoNewPrivs:[[:space:]]*1' /proc/self/status && "
    "grep -q '^CapEff:[[:space:]]*0000000000000000' /proc/self/status && "
    "grep -q '^Uid:[[:space:]]*65534[[:space:]]' /proc/self/status && "
    'test "$(tail -n +3 /proc/net/dev | wc -l)" -eq 1'
)

_READ_CHUNK_BYTES = 65536
_POLL_INTERVAL_SECONDS = 0.02
_THREAD_JOIN_TIMEOUT_SECONDS = 5.0
_TERMINATE_TIMEOUT_SECONDS = 5.0
_VERSION_TIMEOUT_SECONDS = 5.0
_PROBE_TIMEOUT_SECONDS = 10.0


class SandboxError(Exception):
    """Base class for sandbox errors."""


class SandboxConfigurationError(SandboxError):
    """Raised when sandbox policy or backend configuration is invalid."""


class SandboxRequestError(SandboxError):
    """Raised when an execution request is invalid or exceeds policy limits."""


class SandboxUnsupportedPlatformError(SandboxError):
    """Raised when the platform has no implemented and validated backend."""


class SandboxBackendUnavailableError(SandboxError):
    """Raised when the configured backend is missing or not usable."""


class SandboxIsolationError(SandboxError):
    """Raised when OS isolation or resource limits cannot be established."""


class SandboxExecutionError(SandboxError):
    """Raised when the backend cannot be started."""


class SandboxCleanupError(SandboxError):
    """Raised when temporary sandbox resources cannot be cleaned up."""


def _validate_int(value: object, minimum: int, maximum: int, message: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SandboxConfigurationError(message)
    if not minimum <= value <= maximum:
        raise SandboxConfigurationError(message)
    return value


def _validate_float(value: object, minimum: float, maximum: float, message: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SandboxConfigurationError(message)
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise SandboxConfigurationError(message)
    if not minimum < number <= maximum:
        raise SandboxConfigurationError(message)
    return number


def _validate_environment_name(name: object) -> str:
    if not isinstance(name, str) or not _ENVIRONMENT_NAME_PATTERN.fullmatch(name):
        raise SandboxConfigurationError("sandbox environment variable name is invalid")
    if name in _FORBIDDEN_ENVIRONMENT_NAMES or name.startswith(_FORBIDDEN_ENVIRONMENT_PREFIXES):
        raise SandboxConfigurationError("sandbox environment variable name is not allowed")
    return name


def _validate_environment_allowlist(value: object) -> frozenset[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise SandboxConfigurationError("sandbox environment allowlist is invalid")
    names: set[str] = set()
    for name in value:
        names.add(_validate_environment_name(name))
    if len(names) > _MAX_ENVIRONMENT_VARIABLES:
        raise SandboxConfigurationError("sandbox environment allowlist is too large")
    return frozenset(names)


@dataclass(frozen=True, slots=True)
class _RuntimeRootIdentity:
    """Pinned filesystem identity of the runtime root and its mount points."""

    device: int
    inode: int
    mount_points: tuple[tuple[str, int, int], ...]


def _validate_path_component(path: Path, *, allow_sticky: bool, message: str) -> os.stat_result:
    """Validate one directory component of the canonical runtime-root path."""
    try:
        info = path.lstat()
    except OSError:
        raise SandboxConfigurationError(message) from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SandboxConfigurationError(message)
    if os.name == "posix":
        if info.st_uid not in (0, os.geteuid()):
            raise SandboxConfigurationError(message)
        if info.st_mode & 0o022 and not (allow_sticky and info.st_mode & stat.S_ISVTX):
            raise SandboxConfigurationError(message)
    return info


def _validate_runtime_root(value: object) -> tuple[Path, _RuntimeRootIdentity]:
    """Canonicalize and validate the runtime root, returning its pinned identity."""
    if isinstance(value, str):
        value = Path(value)
    if not isinstance(value, Path):
        raise SandboxConfigurationError("sandbox runtime root is invalid")
    if not value.is_absolute():
        raise SandboxConfigurationError("sandbox runtime root is invalid")
    try:
        resolved = value.resolve(strict=True)
    except (OSError, RuntimeError):
        raise SandboxConfigurationError("sandbox runtime root is invalid") from None
    if resolved.parent == resolved or resolved == Path(resolved.anchor):
        raise SandboxConfigurationError("sandbox runtime root is invalid")
    try:
        home = Path.home()
    except RuntimeError:
        home = None
    if home is not None:
        try:
            home_resolved = home.resolve(strict=False)
        except (OSError, RuntimeError):
            home_resolved = home
        if home_resolved == resolved or home_resolved.is_relative_to(resolved):
            raise SandboxConfigurationError("sandbox runtime root is invalid")
    for ancestor in reversed(resolved.parents):
        if ancestor == ancestor.parent:
            continue
        _validate_path_component(
            ancestor, allow_sticky=True, message="sandbox runtime root path is not trusted"
        )
    root_info = _validate_path_component(
        resolved, allow_sticky=False, message="sandbox runtime root is not trusted"
    )
    mount_points: list[tuple[str, int, int]] = []
    for name in SANDBOX_RUNTIME_MOUNT_POINTS:
        mount_info = _validate_path_component(
            resolved / name,
            allow_sticky=False,
            message="sandbox runtime root mount points are not trusted",
        )
        mount_points.append((name, mount_info.st_dev, mount_info.st_ino))
    identity = _RuntimeRootIdentity(
        device=root_info.st_dev, inode=root_info.st_ino, mount_points=tuple(mount_points)
    )
    return resolved, identity


def _verify_runtime_root_identity(policy: SandboxPolicy) -> None:
    """Fail closed unless the runtime root and mount points are the pinned objects."""
    identity = policy._identity
    if identity is None:
        raise SandboxIsolationError("sandbox runtime root identity could not be verified")
    try:
        info = policy.runtime_root.lstat()
    except OSError:
        raise SandboxIsolationError("sandbox runtime root identity could not be verified") from None
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or (info.st_dev, info.st_ino) != (identity.device, identity.inode)
    ):
        raise SandboxIsolationError("sandbox runtime root identity could not be verified")
    for name, device, inode in identity.mount_points:
        try:
            mount_info = (policy.runtime_root / name).lstat()
        except OSError:
            raise SandboxIsolationError(
                "sandbox runtime root identity could not be verified"
            ) from None
        if (
            stat.S_ISLNK(mount_info.st_mode)
            or not stat.S_ISDIR(mount_info.st_mode)
            or (mount_info.st_dev, mount_info.st_ino) != (device, inode)
        ):
            raise SandboxIsolationError("sandbox runtime root identity could not be verified")


def _open_runtime_root(policy: SandboxPolicy) -> int:
    """Open the validated runtime root directory and pin it to its identity."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(policy.runtime_root, flags)
    except OSError:
        raise SandboxIsolationError("sandbox runtime root could not be opened") from None
    identity = policy._identity
    try:
        info = os.fstat(descriptor)
        if identity is None or (info.st_dev, info.st_ino) != (identity.device, identity.inode):
            raise SandboxIsolationError("sandbox runtime root identity could not be verified")
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxPolicy:
    """An immutable, validated sandbox policy with deny-by-default limits.

    ``runtime_root`` is canonicalized at construction and must be a trusted,
    non-symlink directory tree (root or current user owned, not group or
    world writable, except sticky ancestors such as ``/tmp``) that contains
    empty ``proc``, ``dev``, ``tmp`` and ``work`` mount-point directories.
    ``max_output_bytes`` bounds the combined retained stdout and stderr bytes.
    """

    runtime_root: Path
    max_wall_time_seconds: float = 30.0
    max_cpu_seconds: int = 30
    max_memory_bytes: int = 256 * 1024 * 1024
    max_processes: int = 32
    max_open_files: int = 64
    max_file_size_bytes: int = 16 * 1024 * 1024
    max_output_bytes: int = 1024 * 1024
    max_input_bytes: int = 1024 * 1024
    max_input_files: int = 16
    max_input_file_bytes: int = 1024 * 1024
    writable_tmp_bytes: int = 16 * 1024 * 1024
    writable_work_bytes: int = 16 * 1024 * 1024
    environment_allowlist: frozenset[str] = frozenset()
    _identity: _RuntimeRootIdentity | None = field(
        default=None, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        runtime_root, identity = _validate_runtime_root(self.runtime_root)
        object.__setattr__(self, "runtime_root", runtime_root)
        object.__setattr__(self, "_identity", identity)
        object.__setattr__(
            self,
            "max_wall_time_seconds",
            _validate_float(
                self.max_wall_time_seconds,
                0.0,
                _MAX_WALL_TIME_SECONDS,
                "sandbox wall-clock limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_cpu_seconds",
            _validate_int(
                self.max_cpu_seconds, 1, _MAX_CPU_SECONDS, "sandbox CPU limit is invalid"
            ),
        )
        object.__setattr__(
            self,
            "max_memory_bytes",
            _validate_int(
                self.max_memory_bytes,
                _MIN_MEMORY_BYTES,
                _MAX_MEMORY_BYTES,
                "sandbox memory limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_processes",
            _validate_int(
                self.max_processes,
                _MIN_PROCESSES,
                _MAX_PROCESSES,
                "sandbox process limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_open_files",
            _validate_int(
                self.max_open_files,
                _MIN_OPEN_FILES,
                _MAX_OPEN_FILES,
                "sandbox open-file limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_file_size_bytes",
            _validate_int(
                self.max_file_size_bytes,
                _MIN_FILE_SIZE_BYTES,
                _MAX_FILE_SIZE_BYTES,
                "sandbox file-size limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_output_bytes",
            _validate_int(
                self.max_output_bytes,
                _MIN_OUTPUT_BYTES,
                _MAX_OUTPUT_BYTES,
                "sandbox output limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "max_input_bytes",
            _validate_int(
                self.max_input_bytes, 0, _MAX_INPUT_BYTES, "sandbox input limit is invalid"
            ),
        )
        object.__setattr__(
            self,
            "max_input_files",
            _validate_int(
                self.max_input_files, 0, _MAX_INPUT_FILES, "sandbox input-file limit is invalid"
            ),
        )
        object.__setattr__(
            self,
            "max_input_file_bytes",
            _validate_int(
                self.max_input_file_bytes,
                0,
                _MAX_INPUT_FILE_BYTES,
                "sandbox input-file size limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "writable_tmp_bytes",
            _validate_int(
                self.writable_tmp_bytes,
                _MIN_WRITABLE_BYTES,
                _MAX_WRITABLE_BYTES,
                "sandbox temporary-storage limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "writable_work_bytes",
            _validate_int(
                self.writable_work_bytes,
                _MIN_WRITABLE_BYTES,
                _MAX_WRITABLE_BYTES,
                "sandbox workspace-storage limit is invalid",
            ),
        )
        object.__setattr__(
            self,
            "environment_allowlist",
            _validate_environment_allowlist(self.environment_allowlist),
        )


@dataclass(frozen=True, slots=True)
class SandboxInputFile:
    """An immutable read-only input file exposed inside the sandbox workspace."""

    name: str
    content: bytes

    def __post_init__(self) -> None:
        if (
            not isinstance(self.name, str)
            or not self.name
            or len(self.name) > _MAX_INPUT_FILE_NAME_LENGTH
            or not _INPUT_FILE_NAME_PATTERN.fullmatch(self.name)
        ):
            raise SandboxRequestError("sandbox input file name is invalid")
        if not isinstance(self.content, bytes):
            raise SandboxRequestError("sandbox input file content is invalid")
        if len(self.content) > _MAX_INPUT_FILE_BYTES:
            raise SandboxRequestError("sandbox input file is too large")


def _validate_command(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > _MAX_COMMAND_LENGTH:
        raise SandboxRequestError("sandbox command is invalid")
    if not _COMMAND_PATTERN.fullmatch(value):
        raise SandboxRequestError("sandbox command is invalid")
    if value.endswith("/") or "//" in value:
        raise SandboxRequestError("sandbox command is invalid")
    if any(part in (".", "..") for part in value.split("/")):
        raise SandboxRequestError("sandbox command is invalid")
    return value


def _validate_arguments(value: object) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (tuple, list)):
        raise SandboxRequestError("sandbox arguments are invalid")
    arguments: list[str] = []
    for argument in value:
        if not isinstance(argument, str):
            raise SandboxRequestError("sandbox arguments are invalid")
        if "\x00" in argument or len(argument) > _MAX_ARGUMENT_LENGTH:
            raise SandboxRequestError("sandbox arguments are invalid")
        arguments.append(argument)
    if len(arguments) > _MAX_ARGUMENTS:
        raise SandboxRequestError("sandbox arguments are invalid")
    return tuple(arguments)


def _validate_request_environment(value: object) -> Mapping[str, str]:
    if not isinstance(value, Mapping):
        raise SandboxRequestError("sandbox environment is invalid")
    environment: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not _ENVIRONMENT_NAME_PATTERN.fullmatch(key):
            raise SandboxRequestError("sandbox environment is invalid")
        if key in _FORBIDDEN_ENVIRONMENT_NAMES or key.startswith(_FORBIDDEN_ENVIRONMENT_PREFIXES):
            raise SandboxRequestError("sandbox environment variable is not allowed")
        if not isinstance(item, str) or "\x00" in item:
            raise SandboxRequestError("sandbox environment is invalid")
        if len(item) > _MAX_ENVIRONMENT_VALUE_LENGTH:
            raise SandboxRequestError("sandbox environment is invalid")
        environment[key] = item
    if len(environment) > _MAX_ENVIRONMENT_VARIABLES:
        raise SandboxRequestError("sandbox environment is too large")
    return MappingProxyType(environment)


def _validate_input_files(value: object) -> tuple[SandboxInputFile, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (tuple, list)):
        raise SandboxRequestError("sandbox input files are invalid")
    files: list[SandboxInputFile] = []
    names: set[str] = set()
    for item in value:
        if not isinstance(item, SandboxInputFile):
            raise SandboxRequestError("sandbox input files are invalid")
        if item.name in names:
            raise SandboxRequestError("sandbox input file names must be unique")
        names.add(item.name)
        files.append(item)
    if len(files) > _MAX_INPUT_FILES:
        raise SandboxRequestError("sandbox input files are invalid")
    return tuple(files)


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxRequest:
    """An immutable, validated request to execute one command inside the sandbox."""

    command: str
    arguments: tuple[str, ...] = ()
    environment: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    stdin: bytes = b""
    input_files: tuple[SandboxInputFile, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "command", _validate_command(self.command))
        object.__setattr__(self, "arguments", _validate_arguments(self.arguments))
        object.__setattr__(self, "environment", _validate_request_environment(self.environment))
        if not isinstance(self.stdin, bytes):
            raise SandboxRequestError("sandbox standard input is invalid")
        if len(self.stdin) > _MAX_INPUT_BYTES:
            raise SandboxRequestError("sandbox standard input is too large")
        object.__setattr__(self, "input_files", _validate_input_files(self.input_files))


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """An immutable, bounded result of one sandboxed execution."""

    backend: str
    exit_code: int | None
    termination_signal: int | None
    stdout: bytes
    stderr: bytes
    stdout_truncated: bool
    stderr_truncated: bool
    timed_out: bool
    cancelled: bool
    output_limit_exceeded: bool
    duration_seconds: float

    @property
    def succeeded(self) -> bool:
        """Return True only for a clean zero exit without any limit violation."""
        return (
            self.exit_code == 0
            and not self.timed_out
            and not self.cancelled
            and not self.output_limit_exceeded
        )


class SandboxBackend(ABC):
    """An OS-level isolation mechanism that can run a validated sandbox request.

    Implementations are trusted code and are trusted to enforce isolation.
    Injecting a backend is a trusted configuration decision; an untrusted
    ``SandboxRequest`` cannot select or influence the backend. Test-only
    backends (for example host-command backends used in unit tests) do not
    provide isolation and must never be used in production.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the stable backend identifier."""

    @abstractmethod
    def verify(self, policy: SandboxPolicy) -> None:
        """Fail closed unless this backend can establish the required isolation."""

    @abstractmethod
    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        """Return the exact argv that establishes isolation and runs the request.

        ``runtime_root_fd`` is an open descriptor for the validated runtime
        root directory. Backends that support descriptor-based binding must
        bind that descriptor instead of re-resolving the path.
        """


class UnsupportedSandboxBackend(SandboxBackend):
    """A backend for platforms without an implemented and validated mechanism."""

    def __init__(self, platform: str) -> None:
        self._platform = platform

    @property
    def name(self) -> str:
        return SANDBOX_BACKEND_UNSUPPORTED

    def verify(self, policy: SandboxPolicy) -> None:
        raise SandboxUnsupportedPlatformError("sandbox is not supported on this platform")

    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        raise SandboxUnsupportedPlatformError("sandbox is not supported on this platform")


def _find_limit_helper(runtime_root: Path) -> tuple[str, str] | None:
    """Return the runtime-root helper used to apply the process-count limit.

    The helper must be a real regular file inside the runtime root: symlinked
    helper paths (including absolute symlinks that would resolve against the
    host filesystem) are rejected.
    """
    candidates = (
        ("prlimit", ("usr/bin/prlimit", "bin/prlimit")),
        ("bash", ("bin/bash", "usr/bin/bash")),
    )
    for kind, paths in candidates:
        for candidate in paths:
            parts = candidate.split("/")
            current = runtime_root
            valid = True
            for index, part in enumerate(parts):
                current = current / part
                try:
                    info = current.lstat()
                except OSError:
                    valid = False
                    break
                if stat.S_ISLNK(info.st_mode):
                    valid = False
                    break
                if index < len(parts) - 1:
                    if not stat.S_ISDIR(info.st_mode):
                        valid = False
                        break
                elif not stat.S_ISREG(info.st_mode):
                    valid = False
                    break
            if valid:
                return (kind, f"/{candidate}")
    return None


class BubblewrapBackend(SandboxBackend):
    """Linux backend that establishes OS isolation with Bubblewrap (bwrap)."""

    def __init__(self, executable: str | Path | None = None) -> None:
        self._executable = str(executable) if executable is not None else None
        self._verified = False
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return SANDBOX_BACKEND_BUBBLEWRAP

    def _resolve_executable(self) -> str:
        if self._executable is not None:
            candidate = self._executable
        else:
            candidate = shutil.which("bwrap") or ""
        if not candidate or not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
            raise SandboxBackendUnavailableError("sandbox backend executable is not available")
        return candidate

    def _read_version(self, executable: str) -> tuple[int, int, int]:
        try:
            completed = subprocess.run(
                [executable, "--version"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                env={},
                timeout=_VERSION_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise SandboxBackendUnavailableError("sandbox backend is not available") from None
        if completed.returncode != 0:
            raise SandboxBackendUnavailableError("sandbox backend is not available")
        match = _BUBBLEWRAP_VERSION_PATTERN.search(completed.stdout.decode("ascii", "replace"))
        if match is None:
            raise SandboxBackendUnavailableError("sandbox backend version is not supported")
        return (int(match.group(1)), int(match.group(2)), int(match.group(3)))

    def _probe(self, executable: str) -> None:
        argv = [
            executable,
            "--unshare-all",
            "--unshare-user",
            "--disable-userns",
            "--assert-userns-disabled",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--ro-bind",
            "/",
            "/",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--cap-drop",
            "ALL",
            "--uid",
            str(SANDBOX_UID),
            "--gid",
            str(SANDBOX_GID),
            "--",
            "/bin/sh",
            "-c",
            _PROBE_SCRIPT,
        ]
        try:
            completed = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                env={},
                timeout=_PROBE_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise SandboxIsolationError("sandbox isolation could not be established") from None
        if completed.returncode != 0:
            raise SandboxIsolationError("sandbox isolation could not be established")

    def verify(self, policy: SandboxPolicy) -> None:
        executable = self._resolve_executable()
        if _find_limit_helper(policy.runtime_root) is None:
            raise SandboxConfigurationError(
                "sandbox runtime root does not provide a process-limit helper"
            )
        if self._verified:
            return
        with self._lock:
            if self._verified:
                return
            version = self._read_version(executable)
            if version < SANDBOX_MIN_BUBBLEWRAP_VERSION:
                raise SandboxBackendUnavailableError("sandbox backend version is not supported")
            self._probe(executable)
            self._verified = True

    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        executable = self._resolve_executable()
        helper = _find_limit_helper(policy.runtime_root)
        if helper is None:
            raise SandboxConfigurationError(
                "sandbox runtime root does not provide a process-limit helper"
            )
        if runtime_root_fd is not None:
            runtime_root_source = f"/proc/self/fd/{runtime_root_fd}"
        else:
            runtime_root_source = str(policy.runtime_root)
        argv = [
            executable,
            "--unshare-all",
            "--unshare-user",
            "--disable-userns",
            "--assert-userns-disabled",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--ro-bind",
            runtime_root_source,
            "/",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--size",
            str(policy.writable_tmp_bytes),
            "--tmpfs",
            SANDBOX_TMP_DIRECTORY,
            "--size",
            str(policy.writable_work_bytes),
            "--tmpfs",
            SANDBOX_WORK_DIRECTORY,
        ]
        if input_directory is not None:
            for input_file in request.input_files:
                argv.extend(
                    [
                        "--ro-bind",
                        str(input_directory / input_file.name),
                        f"{SANDBOX_WORK_DIRECTORY}/{input_file.name}",
                    ]
                )
        argv.extend(
            [
                "--chdir",
                SANDBOX_WORK_DIRECTORY,
                "--hostname",
                SANDBOX_HOSTNAME,
                "--cap-drop",
                "ALL",
                "--uid",
                str(SANDBOX_UID),
                "--gid",
                str(SANDBOX_GID),
            ]
        )
        for key, value in request.environment.items():
            argv.extend(["--setenv", key, value])
        argv.append("--")
        if helper[0] == "prlimit":
            argv.extend(
                [
                    helper[1],
                    f"--nproc={policy.max_processes}",
                    "--",
                    request.command,
                    *request.arguments,
                ]
            )
        else:
            argv.extend(
                [
                    helper[1],
                    "-c",
                    _BASH_LIMIT_WRAPPER,
                    "agent-sandbox",
                    str(policy.max_processes),
                    request.command,
                    *request.arguments,
                ]
            )
        return tuple(argv)


def default_sandbox_backend() -> SandboxBackend:
    """Return the default backend for the current platform, failing closed elsewhere."""
    if sys.platform.startswith("linux"):
        return BubblewrapBackend()
    return UnsupportedSandboxBackend(sys.platform)


def _validate_request_against_policy(policy: SandboxPolicy, request: SandboxRequest) -> None:
    for name in request.environment:
        if name not in policy.environment_allowlist:
            raise SandboxRequestError("sandbox environment variable is not allowed")
    if len(request.stdin) > policy.max_input_bytes:
        raise SandboxRequestError("sandbox standard input is too large")
    if len(request.input_files) > policy.max_input_files:
        raise SandboxRequestError("too many sandbox input files")
    for input_file in request.input_files:
        if len(input_file.content) > policy.max_input_file_bytes:
            raise SandboxRequestError("sandbox input file is too large")


def _build_preexec(policy: SandboxPolicy) -> object:
    """Return a pre-exec hook that applies operating-system resource limits."""
    import resource

    def apply_limits() -> None:
        resource.setrlimit(resource.RLIMIT_CPU, (policy.max_cpu_seconds, policy.max_cpu_seconds))
        resource.setrlimit(resource.RLIMIT_AS, (policy.max_memory_bytes, policy.max_memory_bytes))
        resource.setrlimit(resource.RLIMIT_NOFILE, (policy.max_open_files, policy.max_open_files))
        resource.setrlimit(
            resource.RLIMIT_FSIZE, (policy.max_file_size_bytes, policy.max_file_size_bytes)
        )
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply_limits


class _OutputState:
    """Thread-safe output buffers sharing one combined byte budget."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.lock = threading.Lock()
        self.stdout = bytearray()
        self.stderr = bytearray()
        self.stdout_truncated = False
        self.stderr_truncated = False
        self.exceeded = False

    def append(self, stream: str, data: bytes) -> None:
        with self.lock:
            buffer = self.stdout if stream == "stdout" else self.stderr
            remaining = self.limit - len(self.stdout) - len(self.stderr)
            if remaining > 0:
                buffer.extend(data[:remaining])
            if len(data) > remaining:
                if stream == "stdout":
                    self.stdout_truncated = True
                else:
                    self.stderr_truncated = True
                self.exceeded = True


def _read_stream(stream: object, state: _OutputState, name: str) -> None:
    try:
        while True:
            data = stream.read(_READ_CHUNK_BYTES)  # type: ignore[attr-defined]
            if not data:
                break
            state.append(name, data)
            if state.exceeded:
                break
    except (OSError, ValueError):
        pass


def _write_stdin(stream: object, data: bytes) -> None:
    try:
        if data:
            stream.write(data)  # type: ignore[attr-defined]
        stream.close()  # type: ignore[attr-defined]
    except (OSError, ValueError):
        pass


class SandboxRunner:
    """Validate, isolate, execute, bound, clean up and report one sandboxed run.

    ``backend`` is trusted code and a trusted configuration decision: when it
    is omitted, ``default_sandbox_backend()`` is used. An untrusted
    ``SandboxRequest`` cannot select or influence the backend. Test-only
    backends (such as host-command backends used in unit tests) do not provide
    isolation and must never be used in production; production code must use
    the verified default backend or an explicitly reviewed real isolation
    backend.
    """

    def __init__(self, policy: SandboxPolicy, *, backend: SandboxBackend | None = None) -> None:
        """Create a runner for ``policy`` with a trusted backend implementation.

        ``backend`` is trusted code; injecting a backend is a trusted
        configuration decision, not untrusted input. When omitted, the
        platform default backend is used (Bubblewrap on Linux, fail-closed
        unsupported backend elsewhere).
        """
        if not isinstance(policy, SandboxPolicy):
            raise SandboxConfigurationError("sandbox policy is invalid")
        if backend is None:
            backend = default_sandbox_backend()
        if not isinstance(backend, SandboxBackend):
            raise SandboxConfigurationError("sandbox backend is invalid")
        self._policy = policy
        self._backend = backend

    @property
    def policy(self) -> SandboxPolicy:
        """Return the immutable policy this runner enforces."""
        return self._policy

    @property
    def backend(self) -> SandboxBackend:
        """Return the backend this runner uses."""
        return self._backend

    def run(
        self, request: SandboxRequest, *, cancel: threading.Event | None = None
    ) -> SandboxResult:
        """Execute one validated request inside the sandbox, or fail closed."""
        if not isinstance(request, SandboxRequest):
            raise SandboxRequestError("sandbox request is invalid")
        if cancel is not None and not isinstance(cancel, threading.Event):
            raise SandboxRequestError("sandbox cancellation signal is invalid")
        _validate_request_against_policy(self._policy, request)
        _verify_runtime_root_identity(self._policy)
        self._backend.verify(self._policy)
        runtime_root_fd = _open_runtime_root(self._policy) if os.name == "posix" else None
        input_directory: Path | None = None
        result: SandboxResult | None = None
        error: BaseException | None = None
        try:
            input_directory = self._prepare_input_directory(request)
            argv = self._backend.build_argv(self._policy, request, input_directory, runtime_root_fd)
            if (
                not isinstance(argv, tuple)
                or not argv
                or any(not isinstance(item, str) or not item for item in argv)
            ):
                raise SandboxConfigurationError("sandbox backend command is invalid")
            result = self._execute(argv, request, cancel, runtime_root_fd)
        except BaseException as exc:  # noqa: BLE001 - cleanup must run on every exit path
            error = exc
        finally:
            if runtime_root_fd is not None:
                try:
                    os.close(runtime_root_fd)
                except OSError:
                    pass
        cleanup_error: SandboxCleanupError | None = None
        try:
            self._cleanup(input_directory)
        except SandboxCleanupError as exc:
            cleanup_error = exc
        if error is not None:
            raise error
        if cleanup_error is not None:
            raise cleanup_error
        assert result is not None
        return result

    def _prepare_input_directory(self, request: SandboxRequest) -> Path | None:
        if not request.input_files:
            return None
        try:
            directory = Path(tempfile.mkdtemp(prefix="agent-sandbox-"))
        except OSError:
            raise SandboxExecutionError("sandbox input directory could not be prepared") from None
        try:
            for input_file in request.input_files:
                target = directory / input_file.name
                with open(target, "wb") as handle:
                    handle.write(input_file.content)
                os.chmod(target, 0o400)
        except OSError:
            shutil.rmtree(directory, ignore_errors=True)
            raise SandboxExecutionError("sandbox input directory could not be prepared") from None
        return directory

    def _cleanup(self, input_directory: Path | None) -> None:
        if input_directory is None:
            return

        def make_writable_and_retry(function: object, path: str, error: object) -> None:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            function(path)  # type: ignore[operator]

        try:
            shutil.rmtree(input_directory, onexc=make_writable_and_retry)
        except OSError:
            raise SandboxCleanupError(
                "sandbox temporary resources could not be cleaned up"
            ) from None

    def _execute(
        self,
        argv: tuple[str, ...],
        request: SandboxRequest,
        cancel: threading.Event | None,
        runtime_root_fd: int | None = None,
    ) -> SandboxResult:
        policy = self._policy
        preexec = _build_preexec(policy) if os.name == "posix" else None
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        pass_fds = (runtime_root_fd,) if runtime_root_fd is not None else ()
        start = time.monotonic()
        try:
            process = subprocess.Popen(
                list(argv),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={},
                start_new_session=os.name == "posix",
                preexec_fn=preexec,
                creationflags=creationflags,
                pass_fds=pass_fds,
            )
        except subprocess.SubprocessError:
            raise SandboxIsolationError(
                "sandbox resource limits could not be established"
            ) from None
        except OSError:
            raise SandboxExecutionError("sandbox backend could not be started") from None
        state = _OutputState(policy.max_output_bytes)
        threads = [
            threading.Thread(
                target=_read_stream, args=(process.stdout, state, "stdout"), daemon=True
            ),
            threading.Thread(
                target=_read_stream, args=(process.stderr, state, "stderr"), daemon=True
            ),
            threading.Thread(target=_write_stdin, args=(process.stdin, request.stdin), daemon=True),
        ]
        for thread in threads:
            thread.start()
        deadline = start + policy.max_wall_time_seconds
        timed_out = False
        cancelled = False
        output_exceeded = False
        while True:
            if process.poll() is not None:
                break
            if cancel is not None and cancel.is_set():
                cancelled = True
                break
            if state.exceeded:
                output_exceeded = True
                break
            if time.monotonic() >= deadline:
                timed_out = True
                break
            time.sleep(_POLL_INTERVAL_SECONDS)
        if timed_out or cancelled or output_exceeded:
            self._terminate(process)
        try:
            returncode = process.wait(timeout=_TERMINATE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self._terminate(process)
            returncode = process.wait()
        duration = time.monotonic() - start
        for thread in threads:
            thread.join(timeout=_THREAD_JOIN_TIMEOUT_SECONDS)
        for stream in (process.stdout, process.stderr, process.stdin):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass
        with state.lock:
            stdout = bytes(state.stdout)
            stderr = bytes(state.stderr)
            stdout_truncated = state.stdout_truncated
            stderr_truncated = state.stderr_truncated
            output_exceeded = output_exceeded or state.exceeded
        if returncode == 125 and _LIMIT_FAILURE_MARKER in stderr:
            raise SandboxIsolationError("sandbox resource limits could not be established")
        if returncode != 0 and stderr.startswith(_PRPLIMIT_FAILURE_PREFIX):
            raise SandboxIsolationError("sandbox resource limits could not be established")
        exit_code = returncode if returncode >= 0 else None
        termination_signal = -returncode if returncode < 0 else None
        return SandboxResult(
            backend=self._backend.name,
            exit_code=exit_code,
            termination_signal=termination_signal,
            stdout=stdout,
            stderr=stderr,
            stdout_truncated=stdout_truncated,
            stderr_truncated=stderr_truncated,
            timed_out=timed_out,
            cancelled=cancelled,
            output_limit_exceeded=output_exceeded,
            duration_seconds=duration,
        )

    def _terminate(self, process: subprocess.Popen[bytes]) -> None:
        if os.name == "posix":
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        else:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=_TERMINATE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
