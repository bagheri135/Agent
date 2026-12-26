"""Tests for the fail-closed OS-enforced sandbox.

Unit tests run on every platform and use test-only backends. The real-backend
tests exercise the Linux Bubblewrap backend against a minimal runtime root
filesystem and are skipped on non-Linux platforms or when ``bwrap`` is not
installed.
"""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from agent import sandbox as sandbox_module
from agent.sandbox import (
    SANDBOX_BACKEND_BUBBLEWRAP,
    SANDBOX_BACKEND_UNSUPPORTED,
    SANDBOX_UID,
    BubblewrapBackend,
    SandboxBackend,
    SandboxBackendUnavailableError,
    SandboxCleanupError,
    SandboxConfigurationError,
    SandboxExecutionError,
    SandboxInputFile,
    SandboxIsolationError,
    SandboxPolicy,
    SandboxRequest,
    SandboxRequestError,
    SandboxResult,
    SandboxRunner,
    SandboxUnsupportedPlatformError,
    UnsupportedSandboxBackend,
    default_sandbox_backend,
)

IS_LINUX = sys.platform.startswith("linux")
IS_POSIX = os.name == "posix"


def _make_runtime_root(base: Path) -> Path:
    root = base / "rootfs"
    root.mkdir(parents=True)
    for name in ("proc", "dev", "tmp", "work"):
        (root / name).mkdir()
    return root


@pytest.fixture()
def runtime_root(tmp_path: Path) -> Path:
    return _make_runtime_root(tmp_path)


@pytest.fixture()
def policy(runtime_root: Path) -> SandboxPolicy:
    return SandboxPolicy(runtime_root=runtime_root)


class _HostCommandBackend(SandboxBackend):
    """Test-only backend that runs a fixed host command without isolation."""

    def __init__(self, argv: tuple[str, ...]) -> None:
        self._argv = argv
        self.verify_calls = 0
        self.build_calls = 0

    @property
    def name(self) -> str:
        return "test-host"

    def verify(self, policy: SandboxPolicy) -> None:
        self.verify_calls += 1

    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        self.build_calls += 1
        return self._argv


class _FailingBackend(SandboxBackend):
    """Test-only backend that fails at a configurable stage."""

    def __init__(
        self,
        *,
        verify_error: Exception | None = None,
        build_error: Exception | None = None,
        argv: tuple[str, ...] = ("/nonexistent/sandbox-binary",),
    ) -> None:
        self._verify_error = verify_error
        self._build_error = build_error
        self._argv = argv

    @property
    def name(self) -> str:
        return "test-failing"

    def verify(self, policy: SandboxPolicy) -> None:
        if self._verify_error is not None:
            raise self._verify_error

    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        if self._build_error is not None:
            raise self._build_error
        return self._argv


def _python_command(source: str) -> tuple[str, ...]:
    return (sys.executable, "-c", source)


def _forbid_process_start(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("no process may be started when the sandbox fails closed")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail)


# ---------------------------------------------------------------------------
# Policy validation
# ---------------------------------------------------------------------------


def test_policy_defaults_are_deny_by_default(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    assert policy.environment_allowlist == frozenset()
    assert policy.max_wall_time_seconds > 0
    assert policy.max_cpu_seconds > 0
    assert policy.max_memory_bytes > 0
    assert policy.max_processes >= 2
    assert policy.max_output_bytes > 0
    assert policy.max_input_bytes >= 0
    assert policy.writable_tmp_bytes > 0
    assert policy.writable_work_bytes > 0


def test_policy_accepts_valid_limits(runtime_root: Path) -> None:
    policy = SandboxPolicy(
        runtime_root=runtime_root,
        max_wall_time_seconds=1.5,
        max_cpu_seconds=2,
        max_memory_bytes=128 * 1024 * 1024,
        max_processes=8,
        max_open_files=64,
        max_file_size_bytes=1024 * 1024,
        max_output_bytes=4096,
        max_input_bytes=1024,
        max_input_files=4,
        max_input_file_bytes=1024,
        writable_tmp_bytes=1024 * 1024,
        writable_work_bytes=1024 * 1024,
        environment_allowlist=frozenset({"PATH", "LANG"}),
    )
    assert policy.max_processes == 8
    assert policy.environment_allowlist == frozenset({"PATH", "LANG"})


def test_policy_accepts_string_runtime_root(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=str(runtime_root))  # type: ignore[arg-type]
    assert policy.runtime_root == runtime_root


def test_policy_accepts_iterable_environment_allowlist(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, environment_allowlist=["PATH", "HOME"])  # type: ignore[arg-type]
    assert policy.environment_allowlist == frozenset({"PATH", "HOME"})


def test_policy_is_immutable(policy: SandboxPolicy) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        policy.max_processes = 1  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        policy.runtime_root = Path("/tmp")  # type: ignore[misc]


def test_policy_rejects_relative_runtime_root(tmp_path: Path) -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=Path("relative/rootfs"))


def test_policy_rejects_missing_runtime_root(tmp_path: Path) -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=tmp_path / "missing")


def test_policy_rejects_file_runtime_root(tmp_path: Path) -> None:
    target = tmp_path / "rootfs"
    target.write_text("not a directory", encoding="utf-8")
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=target)


def test_policy_rejects_non_path_runtime_root() -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=123)  # type: ignore[arg-type]


def test_policy_canonicalizes_symlink_runtime_root(tmp_path: Path) -> None:
    real = _make_runtime_root(tmp_path / "real")
    link = tmp_path / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    policy = SandboxPolicy(runtime_root=link)
    assert policy.runtime_root == real.resolve()


def test_policy_canonicalizes_symlinked_ancestor(tmp_path: Path) -> None:
    real = _make_runtime_root(tmp_path / "real")
    link = tmp_path / "link"
    try:
        link.symlink_to(tmp_path / "real", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    policy = SandboxPolicy(runtime_root=link / "rootfs")
    assert policy.runtime_root == real.resolve()
    assert "link" not in policy.runtime_root.parts


@pytest.mark.skipif(not IS_POSIX, reason="POSIX ownership and permission checks")
def test_policy_rejects_group_writable_runtime_root(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    os.chmod(root, 0o775)
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


@pytest.mark.skipif(not IS_POSIX, reason="POSIX ownership and permission checks")
def test_policy_rejects_world_writable_mount_point(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    os.chmod(root / "work", 0o777)
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


@pytest.mark.skipif(not IS_POSIX, reason="POSIX ownership and permission checks")
def test_policy_rejects_group_writable_ancestor(tmp_path: Path) -> None:
    ancestor = tmp_path / "ancestor"
    ancestor.mkdir()
    root = _make_runtime_root(ancestor)
    os.chmod(ancestor, 0o775)
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


@pytest.mark.skipif(not IS_POSIX, reason="POSIX ownership and permission checks")
def test_policy_allows_sticky_world_writable_ancestor(tmp_path: Path) -> None:
    ancestor = tmp_path / "sticky"
    ancestor.mkdir()
    os.chmod(ancestor, 0o1777)
    root = _make_runtime_root(ancestor)
    policy = SandboxPolicy(runtime_root=root)
    assert policy.runtime_root == root.resolve()


@pytest.mark.skipif(not IS_POSIX, reason="POSIX ownership and permission checks")
def test_policy_rejects_untrusted_owner(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    try:
        os.chown(root, 65534, 65534)
    except (OSError, AttributeError):
        pytest.skip("changing ownership requires privileges")
    if os.geteuid() == 65534:
        pytest.skip("running as the foreign owner")
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


def test_policy_rejects_host_root() -> None:
    anchor = Path(Path.cwd().anchor)
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=anchor)


def test_policy_rejects_runtime_root_containing_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _make_runtime_root(tmp_path)
    fake_home = root / "home" / "user"
    fake_home.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


@pytest.mark.parametrize("missing", ["proc", "dev", "tmp", "work"])
def test_policy_rejects_missing_mount_points(tmp_path: Path, missing: str) -> None:
    root = _make_runtime_root(tmp_path)
    (root / missing).rmdir()
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


def test_policy_rejects_symlink_mount_point(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    (root / "work").rmdir()
    target = tmp_path / "elsewhere"
    target.mkdir()
    try:
        (root / "work").symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=root)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("max_wall_time_seconds", 0),
        ("max_wall_time_seconds", -1),
        ("max_wall_time_seconds", float("nan")),
        ("max_wall_time_seconds", float("inf")),
        ("max_wall_time_seconds", True),
        ("max_wall_time_seconds", "5"),
        ("max_wall_time_seconds", 3601),
        ("max_cpu_seconds", 0),
        ("max_cpu_seconds", -1),
        ("max_cpu_seconds", 3601),
        ("max_cpu_seconds", True),
        ("max_cpu_seconds", 1.5),
        ("max_memory_bytes", 0),
        ("max_memory_bytes", 1024),
        ("max_memory_bytes", 64 * 1024 * 1024 * 1024 + 1),
        ("max_memory_bytes", True),
        ("max_processes", 0),
        ("max_processes", 1),
        ("max_processes", 4097),
        ("max_processes", True),
        ("max_open_files", 0),
        ("max_open_files", 8),
        ("max_open_files", 65537),
        ("max_open_files", True),
        ("max_file_size_bytes", 0),
        ("max_file_size_bytes", -1),
        ("max_file_size_bytes", 4 * 1024 * 1024 * 1024 + 1),
        ("max_file_size_bytes", True),
        ("max_output_bytes", 0),
        ("max_output_bytes", 64 * 1024 * 1024 + 1),
        ("max_output_bytes", True),
        ("max_input_bytes", -1),
        ("max_input_bytes", 64 * 1024 * 1024 + 1),
        ("max_input_bytes", True),
        ("max_input_files", -1),
        ("max_input_files", 257),
        ("max_input_files", True),
        ("max_input_file_bytes", -1),
        ("max_input_file_bytes", 64 * 1024 * 1024 + 1),
        ("max_input_file_bytes", True),
        ("writable_tmp_bytes", 0),
        ("writable_tmp_bytes", 1024),
        ("writable_tmp_bytes", 1024 * 1024 * 1024 + 1),
        ("writable_tmp_bytes", True),
        ("writable_work_bytes", 0),
        ("writable_work_bytes", 1024),
        ("writable_work_bytes", 1024 * 1024 * 1024 + 1),
        ("writable_work_bytes", True),
    ],
)
def test_policy_rejects_invalid_limits(runtime_root: Path, field_name: str, value: object) -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=runtime_root, **{field_name: value})


@pytest.mark.parametrize(
    "allowlist",
    [
        "PATH",
        b"PATH",
        123,
        ["1BAD"],
        ["BAD-NAME"],
        ["LD_PRELOAD"],
        ["LD_LIBRARY_PATH"],
        ["PYTHONPATH"],
        ["PYTHONHOME"],
        ["BASH_ENV"],
        ["BASH_FUNC_x"],
        ["GCONV_PATH"],
        ["GLIBC_TUNABLES"],
        ["IFS"],
        [""],
        [123],
    ],
)
def test_policy_rejects_invalid_environment_allowlist(
    runtime_root: Path, allowlist: object
) -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=runtime_root, environment_allowlist=allowlist)  # type: ignore[arg-type]


def test_policy_rejects_oversized_environment_allowlist(runtime_root: Path) -> None:
    names = [f"VAR_{index}" for index in range(33)]
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=runtime_root, environment_allowlist=frozenset(names))


# ---------------------------------------------------------------------------
# Request validation
# ---------------------------------------------------------------------------


def test_request_defaults() -> None:
    request = SandboxRequest(command="/bin/sh")
    assert request.arguments == ()
    assert dict(request.environment) == {}
    assert request.stdin == b""
    assert request.input_files == ()


def test_request_accepts_valid_values() -> None:
    request = SandboxRequest(
        command="/usr/bin/python3.12",
        arguments=("-c", "print('hello world')", "--flag=value"),
        environment={"PATH": "/bin", "LANG": "C.UTF-8"},
        stdin=b"input",
        input_files=(SandboxInputFile(name="data.txt", content=b"payload"),),
    )
    assert request.command == "/usr/bin/python3.12"
    assert request.arguments == ("-c", "print('hello world')", "--flag=value")
    assert request.environment["PATH"] == "/bin"
    assert request.input_files[0].name == "data.txt"


def test_request_accepts_list_arguments_and_input_files() -> None:
    request = SandboxRequest(
        command="/bin/echo",
        arguments=["hello"],  # type: ignore[arg-type]
        input_files=[SandboxInputFile(name="a.txt", content=b"a")],  # type: ignore[arg-type]
    )
    assert request.arguments == ("hello",)
    assert isinstance(request.input_files, tuple)


def test_request_is_immutable() -> None:
    request = SandboxRequest(command="/bin/sh", environment={"PATH": "/bin"})
    with pytest.raises(dataclasses.FrozenInstanceError):
        request.command = "/bin/bash"  # type: ignore[misc]
    with pytest.raises(TypeError):
        request.environment["PATH"] = "/usr/bin"  # type: ignore[index]


def test_input_file_is_immutable() -> None:
    input_file = SandboxInputFile(name="a.txt", content=b"a")
    with pytest.raises(dataclasses.FrozenInstanceError):
        input_file.name = "b.txt"  # type: ignore[misc]


@pytest.mark.parametrize(
    "command",
    [
        "",
        "bin/sh",
        "/bin/../sh",
        "/bin/./sh",
        "/bin//sh",
        "/bin/sh/",
        "/bin/sh\x00",
        "/bin/sh;rm -rf /",
        "/bin/sh -c id",
        "/bin/sh\n",
        "/bin/$HOME",
        "/bin/sh'",
        "/" + "a" * 5000,
        123,
        None,
    ],
)
def test_request_rejects_invalid_command(command: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command=command)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "arguments",
    [
        "abc",
        b"abc",
        {"a": "b"},
        [123],
        ["a\x00b"],
        ["x" * 5000],
        ["a"] * 257,
        123,
    ],
)
def test_request_rejects_invalid_arguments(arguments: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", arguments=arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "environment",
    [
        "PATH=/bin",
        [("PATH", "/bin")],
        {"PATH": 1},
        {"PATH": b"/bin"},
        {"1BAD": "x"},
        {"BAD-NAME": "x"},
        {"": "x"},
        {"LD_PRELOAD": "/tmp/evil.so"},
        {"LD_LIBRARY_PATH": "/tmp"},
        {"PYTHONPATH": "/tmp"},
        {"PYTHONSTARTUP": "/tmp/x.py"},
        {"BASH_ENV": "/tmp/x.sh"},
        {"BASH_FUNC_x": "() { :; }"},
        {"GCONV_PATH": "/tmp"},
        {"PATH": "a\x00b"},
        {"PATH": "x" * 5000},
        {f"VAR_{index}": "x" for index in range(33)},
    ],
)
def test_request_rejects_invalid_environment(environment: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", environment=environment)  # type: ignore[arg-type]


@pytest.mark.parametrize("stdin", ["text", bytearray(b"x"), 123, None])
def test_request_rejects_invalid_stdin(stdin: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", stdin=stdin)  # type: ignore[arg-type]


def test_request_rejects_oversized_stdin() -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", stdin=b"x" * (64 * 1024 * 1024 + 1))


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", ".hidden", "a/b", "../a", "a\\b", "a b", "a\x00b", "x" * 129, 123],
)
def test_input_file_rejects_invalid_names(name: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxInputFile(name=name, content=b"x")  # type: ignore[arg-type]


@pytest.mark.parametrize("content", ["text", bytearray(b"x"), 123, None])
def test_input_file_rejects_invalid_content(content: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxInputFile(name="a.txt", content=content)  # type: ignore[arg-type]


def test_input_file_rejects_oversized_content() -> None:
    with pytest.raises(SandboxRequestError):
        SandboxInputFile(name="a.txt", content=b"x" * (64 * 1024 * 1024 + 1))


def test_request_rejects_duplicate_input_file_names() -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(
            command="/bin/sh",
            input_files=(
                SandboxInputFile(name="a.txt", content=b"a"),
                SandboxInputFile(name="a.txt", content=b"b"),
            ),
        )


@pytest.mark.parametrize("input_files", ["a.txt", [("a.txt", b"x")], [123], 123])
def test_request_rejects_invalid_input_files(input_files: object) -> None:
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", input_files=input_files)  # type: ignore[arg-type]


def test_request_rejects_too_many_input_files() -> None:
    files = tuple(SandboxInputFile(name=f"f{index}.txt", content=b"x") for index in range(257))
    with pytest.raises(SandboxRequestError):
        SandboxRequest(command="/bin/sh", input_files=files)


# ---------------------------------------------------------------------------
# Runner configuration and policy-dependent validation
# ---------------------------------------------------------------------------


def test_runner_rejects_invalid_policy() -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxRunner(object())  # type: ignore[arg-type]


def test_runner_rejects_invalid_backend(policy: SandboxPolicy) -> None:
    with pytest.raises(SandboxConfigurationError):
        SandboxRunner(policy, backend=object())  # type: ignore[arg-type]


def test_runner_rejects_invalid_request(policy: SandboxPolicy) -> None:
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    with pytest.raises(SandboxRequestError):
        runner.run(object())  # type: ignore[arg-type]


def test_runner_rejects_invalid_cancel_signal(policy: SandboxPolicy) -> None:
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    with pytest.raises(SandboxRequestError):
        runner.run(SandboxRequest(command="/bin/sh"), cancel="stop")  # type: ignore[arg-type]


def test_runner_rejects_environment_not_in_allowlist(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxRequestError):
        runner.run(SandboxRequest(command="/bin/sh", environment={"PATH": "/bin"}))
    assert backend.verify_calls == 0
    assert backend.build_calls == 0


def test_runner_rejects_stdin_over_policy_limit(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_input_bytes=4)
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    with pytest.raises(SandboxRequestError):
        runner.run(SandboxRequest(command="/bin/sh", stdin=b"12345"))


def test_runner_rejects_too_many_input_files(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_input_files=1)
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    request = SandboxRequest(
        command="/bin/sh",
        input_files=(
            SandboxInputFile(name="a.txt", content=b"a"),
            SandboxInputFile(name="b.txt", content=b"b"),
        ),
    )
    with pytest.raises(SandboxRequestError):
        runner.run(request)


def test_runner_rejects_input_file_over_policy_limit(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_input_file_bytes=4)
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    request = SandboxRequest(
        command="/bin/sh", input_files=(SandboxInputFile(name="a.txt", content=b"12345"),)
    )
    with pytest.raises(SandboxRequestError):
        runner.run(request)


def test_runner_exposes_policy_and_backend(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    assert runner.policy is policy
    assert runner.backend is backend


# ---------------------------------------------------------------------------
# Fail-closed behavior: no fallback to ordinary process execution
# ---------------------------------------------------------------------------


def test_unsupported_backend_denies_execution_without_fallback(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    runner = SandboxRunner(policy, backend=UnsupportedSandboxBackend("win32"))
    with pytest.raises(SandboxUnsupportedPlatformError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_unsupported_backend_build_argv_denies(policy: SandboxPolicy) -> None:
    backend = UnsupportedSandboxBackend("darwin")
    assert backend.name == SANDBOX_BACKEND_UNSUPPORTED
    with pytest.raises(SandboxUnsupportedPlatformError):
        backend.build_argv(policy, SandboxRequest(command="/bin/sh"), None)


def test_default_backend_is_unsupported_off_linux() -> None:
    backend = default_sandbox_backend()
    if IS_LINUX:
        assert backend.name == SANDBOX_BACKEND_BUBBLEWRAP
    else:
        assert isinstance(backend, UnsupportedSandboxBackend)
        assert backend.name == SANDBOX_BACKEND_UNSUPPORTED


def test_default_backend_denies_execution_off_linux(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    if IS_LINUX:
        pytest.skip("Linux has a production backend")
    _forbid_process_start(monkeypatch)
    runner = SandboxRunner(policy)
    with pytest.raises(SandboxUnsupportedPlatformError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_verify_failure_denies_execution_without_fallback(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    backend = _FailingBackend(verify_error=SandboxIsolationError("isolation unavailable"))
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxIsolationError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_backend_unavailable_denies_execution_without_fallback(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    backend = _FailingBackend(
        verify_error=SandboxBackendUnavailableError("backend executable is not available")
    )
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxBackendUnavailableError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_build_failure_denies_execution_without_fallback(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    backend = _FailingBackend(build_error=SandboxConfigurationError("backend command is invalid"))
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxConfigurationError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_invalid_backend_argv_denies_execution_without_fallback(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    for argv in ((), ("",), ("/bin/sh", 123)):
        runner = SandboxRunner(policy, backend=_FailingBackend(argv=argv))  # type: ignore[arg-type]
        with pytest.raises(SandboxConfigurationError):
            runner.run(SandboxRequest(command="/bin/sh"))


def test_missing_bubblewrap_executable_fails_closed(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_process_start(monkeypatch)
    backend = BubblewrapBackend(executable="/nonexistent/bwrap")
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxBackendUnavailableError):
        runner.run(SandboxRequest(command="/bin/sh"))


def test_bubblewrap_verify_requires_limit_helper(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=sys.executable)
    with pytest.raises(SandboxConfigurationError):
        backend.verify(policy)


def test_bubblewrap_verify_rejects_unsupported_version(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=sys.executable)

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, b"bubblewrap 0.7.0\n", b"")

    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    with pytest.raises(SandboxBackendUnavailableError):
        backend.verify(policy)


def test_bubblewrap_verify_rejects_unparseable_version(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = runtime_root / "bin" / "bash"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=sys.executable)

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, b"not a version", b"")

    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    with pytest.raises(SandboxBackendUnavailableError):
        backend.verify(policy)


def test_bubblewrap_verify_fails_when_probe_fails(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=sys.executable)
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(list(argv))
        if "--version" in argv:
            return subprocess.CompletedProcess(argv, 0, b"bubblewrap 0.12.0\n", b"")
        return subprocess.CompletedProcess(argv, 1, b"", b"bwrap: Creating new namespace failed")

    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    with pytest.raises(SandboxIsolationError):
        backend.verify(policy)
    assert len(calls) == 2


def test_bubblewrap_verify_succeeds_and_caches_probe(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=sys.executable)
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(list(argv))
        if "--version" in argv:
            return subprocess.CompletedProcess(argv, 0, b"bubblewrap 0.12.0\n", b"")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    backend.verify(policy)
    backend.verify(policy)
    assert len(calls) == 2


def test_bubblewrap_build_argv_contains_isolation_flags(runtime_root: Path, tmp_path: Path) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(
        runtime_root=runtime_root,
        max_processes=7,
        writable_tmp_bytes=1024 * 1024,
        writable_work_bytes=2 * 1024 * 1024,
        environment_allowlist=frozenset({"PATH"}),
    )
    request = SandboxRequest(
        command="/bin/sh",
        arguments=("-c", "echo hi"),
        environment={"PATH": "/bin"},
        input_files=(SandboxInputFile(name="data.txt", content=b"payload"),),
    )
    executable = runtime_root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    backend = BubblewrapBackend(executable=executable)
    input_directory = tmp_path / "inputs"
    argv = backend.build_argv(policy, request, input_directory)
    joined = " ".join(argv)
    assert argv[0] == str(executable)
    for flag in (
        "--unshare-all",
        "--unshare-user",
        "--disable-userns",
        "--assert-userns-disabled",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--cap-drop ALL",
        "--hostname sandbox",
        "--chdir /work",
        "--proc /proc",
        "--dev /dev",
        "--ro-bind",
        "--tmpfs /tmp",
        "--tmpfs /work",
        "--size 1048576",
        "--size 2097152",
        "--uid 65534",
        "--gid 65534",
        "--setenv PATH /bin",
    ):
        assert flag in joined
    assert str(runtime_root) in argv
    assert f"--ro-bind {input_directory / 'data.txt'} /work/data.txt" in joined
    assert argv[-6:] == ("/usr/bin/prlimit", "--nproc=7", "--", "/bin/sh", "-c", "echo hi")


def test_bubblewrap_build_argv_uses_bash_wrapper_without_prlimit(runtime_root: Path) -> None:
    helper = runtime_root / "bin" / "bash"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root, max_processes=5)
    request = SandboxRequest(command="/bin/echo", arguments=("hello",))
    executable = runtime_root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    backend = BubblewrapBackend(executable=executable)
    argv = backend.build_argv(policy, request, None)
    assert argv[-7] == "/bin/bash"
    assert argv[-6] == "-c"
    assert argv[-4:] == ("agent-sandbox", "5", "/bin/echo", "hello")
    assert "ulimit -u" in argv[-5]


def test_bubblewrap_build_argv_requires_limit_helper(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    executable = runtime_root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    backend = BubblewrapBackend(executable=executable)
    with pytest.raises(SandboxConfigurationError):
        backend.build_argv(policy, SandboxRequest(command="/bin/sh"), None)


def test_bubblewrap_build_argv_requires_executable(runtime_root: Path) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable="/nonexistent/bwrap")
    with pytest.raises(SandboxBackendUnavailableError):
        backend.build_argv(policy, SandboxRequest(command="/bin/sh"), None)


def test_bubblewrap_build_argv_uses_runtime_root_descriptor(runtime_root: Path) -> None:
    helper = runtime_root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    helper.write_text("", encoding="utf-8")
    executable = runtime_root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = BubblewrapBackend(executable=executable)
    argv = backend.build_argv(policy, SandboxRequest(command="/bin/sh"), None, 7)
    index = argv.index("--ro-bind")
    assert argv[index + 1] == "/proc/self/fd/7"
    assert argv[index + 2] == "/"
    assert str(runtime_root) not in argv


def test_limit_helper_symlink_to_host_path_is_rejected(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    helper = root / "usr" / "bin" / "prlimit"
    helper.parent.mkdir(parents=True)
    try:
        helper.symlink_to("/bin/sh")
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    executable = root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    policy = SandboxPolicy(runtime_root=root)
    backend = BubblewrapBackend(executable=executable)
    with pytest.raises(SandboxConfigurationError):
        backend.verify(policy)


def test_limit_helper_symlinked_bash_is_rejected(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    helper = root / "bin" / "bash"
    helper.parent.mkdir(parents=True)
    try:
        helper.symlink_to("/bin/sh")
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    executable = root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    policy = SandboxPolicy(runtime_root=root)
    backend = BubblewrapBackend(executable=executable)
    with pytest.raises(SandboxConfigurationError):
        backend.verify(policy)


def test_limit_helper_ignores_symlinked_bin_directory(tmp_path: Path) -> None:
    root = _make_runtime_root(tmp_path)
    (root / "usr" / "bin").mkdir(parents=True)
    (root / "usr" / "bin" / "prlimit").write_text("", encoding="utf-8")
    try:
        (root / "bin").symlink_to("usr/bin", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    executable = root / "bwrap"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    policy = SandboxPolicy(runtime_root=root)
    backend = BubblewrapBackend(executable=executable)
    argv = backend.build_argv(policy, SandboxRequest(command="/bin/sh"), None)
    assert "/usr/bin/prlimit" in argv


def test_runtime_root_replacement_after_policy_construction_fails_closed(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    _forbid_process_start(monkeypatch)
    moved = runtime_root.with_name("rootfs-moved")
    runtime_root.rename(moved)
    try:
        replacement = _make_runtime_root(runtime_root.parent)
        assert replacement == runtime_root
        with pytest.raises(SandboxIsolationError):
            runner.run(SandboxRequest(command="/bin/sh"))
    finally:
        shutil.rmtree(runtime_root, ignore_errors=True)
        moved.rename(runtime_root)
    assert backend.build_calls == 0


def test_mount_point_replacement_fails_closed(
    runtime_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    _forbid_process_start(monkeypatch)
    work = runtime_root / "work"
    replacement = runtime_root / "work-replacement"
    replacement.mkdir()
    work.rmdir()
    replacement.rename(work)
    with pytest.raises(SandboxIsolationError):
        runner.run(SandboxRequest(command="/bin/sh"))
    assert backend.build_calls == 0


def test_runtime_root_symlink_replacement_fails_closed(
    runtime_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    _forbid_process_start(monkeypatch)
    moved = runtime_root.with_name("rootfs-moved")
    runtime_root.rename(moved)
    try:
        runtime_root.symlink_to(tmp_path, target_is_directory=True)
        with pytest.raises(SandboxIsolationError):
            runner.run(SandboxRequest(command="/bin/sh"))
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not supported in this environment")
    finally:
        if runtime_root.is_symlink():
            runtime_root.unlink()
        moved.rename(runtime_root)
    assert backend.build_calls == 0


# ---------------------------------------------------------------------------
# Runner execution with a test-only host-command backend
# ---------------------------------------------------------------------------


def test_runner_runs_command_and_captures_output(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(_python_command("import sys; sys.stdout.write('hello')"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert isinstance(result, SandboxResult)
    assert result.backend == "test-host"
    assert result.exit_code == 0
    assert result.termination_signal is None
    assert result.stdout == b"hello"
    assert result.stderr == b""
    assert result.succeeded is True
    assert result.timed_out is False
    assert result.cancelled is False
    assert result.output_limit_exceeded is False
    assert result.stdout_truncated is False
    assert result.stderr_truncated is False
    assert result.duration_seconds >= 0
    assert backend.verify_calls == 1
    assert backend.build_calls == 1


def test_runner_result_is_immutable(policy: SandboxPolicy) -> None:
    runner = SandboxRunner(policy, backend=_HostCommandBackend(_python_command("pass")))
    result = runner.run(SandboxRequest(command="/bin/sh"))
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.exit_code = 1  # type: ignore[misc]


def test_runner_passes_stdin(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(_python_command("import sys; sys.stdout.write(sys.stdin.read())"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh", stdin=b"input-data"))
    assert result.exit_code == 0
    assert result.stdout == b"input-data"


def test_runner_reports_nonzero_exit(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(_python_command("import sys; sys.exit(3)"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.exit_code == 3
    assert result.termination_signal is None
    assert result.succeeded is False


@pytest.mark.skipif(not IS_POSIX, reason="POSIX signal semantics")
def test_runner_reports_signal_termination(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(
        _python_command("import os, signal; os.kill(os.getpid(), signal.SIGTERM)")
    )
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.exit_code is None
    assert result.termination_signal == signal.SIGTERM
    assert result.succeeded is False


def test_runner_does_not_inherit_host_environment(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_SANDBOX_HOST_SECRET", "host-secret-value")
    backend = _HostCommandBackend(_python_command("import os; print(sorted(os.environ.keys()))"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.exit_code == 0
    assert b"AGENT_SANDBOX_HOST_SECRET" not in result.stdout


def test_runner_enforces_wall_clock_timeout(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_wall_time_seconds=0.5)
    backend = _HostCommandBackend(_python_command("import time; time.sleep(30)"))
    runner = SandboxRunner(policy, backend=backend)
    started = time.monotonic()
    result = runner.run(SandboxRequest(command="/bin/sh"))
    elapsed = time.monotonic() - started
    assert result.timed_out is True
    assert result.cancelled is False
    assert result.exit_code != 0
    assert result.succeeded is False
    assert elapsed < 10
    assert result.duration_seconds < 10


def test_runner_enforces_cancellation(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_wall_time_seconds=30)
    backend = _HostCommandBackend(_python_command("import time; time.sleep(30)"))
    runner = SandboxRunner(policy, backend=backend)
    cancel = threading.Event()
    outcome: dict[str, SandboxResult] = {}

    def run() -> None:
        outcome["result"] = runner.run(SandboxRequest(command="/bin/sh"), cancel=cancel)

    thread = threading.Thread(target=run)
    started = time.monotonic()
    thread.start()
    time.sleep(0.3)
    cancel.set()
    thread.join(timeout=15)
    elapsed = time.monotonic() - started
    assert "result" in outcome
    result = outcome["result"]
    assert result.cancelled is True
    assert result.timed_out is False
    assert result.exit_code != 0
    assert result.succeeded is False
    assert elapsed < 10


def test_runner_bounds_stdout(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=1024)
    backend = _HostCommandBackend(_python_command("import sys; sys.stdout.write('x' * 200000)"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert len(result.stdout) == 1024
    assert result.stdout_truncated is True
    assert result.stderr_truncated is False
    assert result.output_limit_exceeded is True
    assert result.succeeded is False


def test_runner_bounds_stderr(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=512)
    backend = _HostCommandBackend(_python_command("import sys; sys.stderr.write('y' * 200000)"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert len(result.stderr) == 512
    assert result.stderr_truncated is True
    assert result.stdout_truncated is False
    assert result.output_limit_exceeded is True


def test_runner_accepts_output_exactly_at_limit(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=16)
    backend = _HostCommandBackend(_python_command("import sys; sys.stdout.write('x' * 16)"))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.stdout == b"x" * 16
    assert result.stdout_truncated is False
    assert result.output_limit_exceeded is False
    assert result.succeeded is True


def test_runner_accepts_combined_output_exactly_at_limit(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=16)
    source = (
        "import sys; sys.stdout.write('x' * 15); sys.stdout.flush(); "
        "sys.stderr.write('y'); sys.stderr.flush()"
    )
    backend = _HostCommandBackend(_python_command(source))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.stdout == b"x" * 15
    assert result.stderr == b"y"
    assert result.stdout_truncated is False
    assert result.stderr_truncated is False
    assert result.output_limit_exceeded is False
    assert result.succeeded is True


def test_runner_rejects_combined_output_over_limit(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=16)
    source = (
        "import sys, time; sys.stdout.write('x' * 16); sys.stdout.flush(); "
        "time.sleep(0.3); sys.stderr.write('y'); sys.stderr.flush()"
    )
    backend = _HostCommandBackend(_python_command(source))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    # Both streams share one budget; which stream is truncated depends on the
    # order the reader threads observe EOF, so only the shared bound is asserted.
    assert len(result.stdout) + len(result.stderr) == 16
    assert set(result.stdout) <= {ord("x")}
    assert set(result.stderr) <= {ord("y")}
    assert result.stdout_truncated or result.stderr_truncated
    assert result.output_limit_exceeded is True
    assert result.succeeded is False


def test_runner_bounds_concurrent_combined_output(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_output_bytes=4096)
    source = (
        "import sys, threading\n"
        "def writer(stream, ch):\n"
        "    for _ in range(200):\n"
        "        stream.write(ch * 100)\n"
        "        stream.flush()\n"
        "t1 = threading.Thread(target=writer, args=(sys.stdout, 'o'))\n"
        "t2 = threading.Thread(target=writer, args=(sys.stderr, 'e'))\n"
        "t1.start(); t2.start(); t1.join(); t2.join()\n"
    )
    backend = _HostCommandBackend(_python_command(source))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert len(result.stdout) + len(result.stderr) <= 4096
    assert result.output_limit_exceeded is True
    assert result.succeeded is False
    assert result.stdout_truncated or result.stderr_truncated


def test_runner_reports_execution_error_when_backend_cannot_start(policy: SandboxPolicy) -> None:
    backend = _HostCommandBackend(("/nonexistent/sandbox-binary-xyz",))
    runner = SandboxRunner(policy, backend=backend)
    with pytest.raises(SandboxExecutionError):
        runner.run(SandboxRequest(command="/bin/sh"))


@pytest.mark.skipif(not IS_POSIX, reason="POSIX resource limits")
def test_runner_applies_resource_limits(runtime_root: Path) -> None:
    policy = SandboxPolicy(
        runtime_root=runtime_root,
        max_cpu_seconds=5,
        max_memory_bytes=256 * 1024 * 1024,
        max_open_files=64,
        max_file_size_bytes=1024 * 1024,
    )
    source = (
        "import resource; "
        "print(resource.getrlimit(resource.RLIMIT_CPU)[0], "
        "resource.getrlimit(resource.RLIMIT_AS)[0], "
        "resource.getrlimit(resource.RLIMIT_NOFILE)[0], "
        "resource.getrlimit(resource.RLIMIT_FSIZE)[0], "
        "resource.getrlimit(resource.RLIMIT_CORE)[0])"
    )
    backend = _HostCommandBackend(_python_command(source))
    runner = SandboxRunner(policy, backend=backend)
    result = runner.run(SandboxRequest(command="/bin/sh"))
    assert result.exit_code == 0
    assert result.stdout.decode().strip() == f"5 {256 * 1024 * 1024} 64 1048576 0"


def test_runner_cleans_up_input_directory_after_success(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[Path] = []
    real_mkdtemp = sandbox_module.tempfile.mkdtemp

    def recording_mkdtemp(*args: object, **kwargs: object) -> str:
        path = real_mkdtemp(*args, **kwargs)
        created.append(Path(path))
        return path

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", recording_mkdtemp)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    request = SandboxRequest(
        command="/bin/sh", input_files=(SandboxInputFile(name="data.txt", content=b"payload"),)
    )
    result = runner.run(request)
    assert result.exit_code == 0
    assert len(created) == 1
    assert not created[0].exists()


def test_runner_cleans_up_input_directory_after_timeout(runtime_root: Path) -> None:
    policy = SandboxPolicy(runtime_root=runtime_root, max_wall_time_seconds=0.3)
    created: list[Path] = []
    real_mkdtemp = sandbox_module.tempfile.mkdtemp

    def recording_mkdtemp(*args: object, **kwargs: object) -> str:
        path = real_mkdtemp(*args, **kwargs)
        created.append(Path(path))
        return path

    original = sandbox_module.tempfile.mkdtemp
    sandbox_module.tempfile.mkdtemp = recording_mkdtemp  # type: ignore[assignment]
    try:
        backend = _HostCommandBackend(_python_command("import time; time.sleep(30)"))
        runner = SandboxRunner(policy, backend=backend)
        request = SandboxRequest(
            command="/bin/sh", input_files=(SandboxInputFile(name="data.txt", content=b"payload"),)
        )
        result = runner.run(request)
    finally:
        sandbox_module.tempfile.mkdtemp = original  # type: ignore[assignment]
    assert result.timed_out is True
    assert len(created) == 1
    assert not created[0].exists()


def test_runner_cleans_up_input_directory_after_backend_failure(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[Path] = []
    real_mkdtemp = sandbox_module.tempfile.mkdtemp

    def recording_mkdtemp(*args: object, **kwargs: object) -> str:
        path = real_mkdtemp(*args, **kwargs)
        created.append(Path(path))
        return path

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", recording_mkdtemp)
    backend = _FailingBackend(build_error=SandboxConfigurationError("backend command is invalid"))
    runner = SandboxRunner(policy, backend=backend)
    request = SandboxRequest(
        command="/bin/sh", input_files=(SandboxInputFile(name="data.txt", content=b"payload"),)
    )
    with pytest.raises(SandboxConfigurationError):
        runner.run(request)
    assert len(created) == 1
    assert not created[0].exists()


def test_runner_reports_cleanup_failure(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_rmtree(*args: object, **kwargs: object) -> None:
        raise OSError("cleanup failed")

    monkeypatch.setattr(sandbox_module.shutil, "rmtree", failing_rmtree)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    request = SandboxRequest(
        command="/bin/sh", input_files=(SandboxInputFile(name="data.txt", content=b"payload"),)
    )
    with pytest.raises(SandboxCleanupError):
        runner.run(request)


def test_runner_reports_input_preparation_failure(
    policy: SandboxPolicy, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_mkdtemp(*args: object, **kwargs: object) -> str:
        raise OSError("no space")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", failing_mkdtemp)
    backend = _HostCommandBackend(_python_command("pass"))
    runner = SandboxRunner(policy, backend=backend)
    request = SandboxRequest(
        command="/bin/sh", input_files=(SandboxInputFile(name="data.txt", content=b"payload"),)
    )
    with pytest.raises(SandboxExecutionError):
        runner.run(request)


# ---------------------------------------------------------------------------
# Real Linux Bubblewrap backend
# ---------------------------------------------------------------------------

_ROOTFS_BINARIES = (
    "/bin/sh",
    "/bin/dash",
    "/bin/bash",
    "/bin/cat",
    "/bin/ls",
    "/bin/sleep",
    "/bin/echo",
    "/bin/touch",
    "/bin/mkdir",
    "/bin/pwd",
    "/bin/rm",
    "/bin/dd",
    "/usr/bin/id",
    "/usr/bin/env",
    "/usr/bin/head",
    "/usr/bin/wc",
    "/usr/bin/yes",
    "/usr/bin/seq",
    "/usr/bin/stat",
    "/usr/bin/readlink",
    "/usr/bin/printf",
    "/usr/bin/true",
    "/usr/bin/false",
    "/usr/bin/kill",
    "/usr/bin/tr",
    "/usr/bin/tail",
    "/usr/bin/grep",
    "/usr/bin/hostname",
    "/usr/bin/awk",
    "/usr/bin/sed",
    "/usr/bin/cut",
    "/usr/bin/prlimit",
    "/usr/bin/unshare",
    "/usr/bin/setsid",
)

_LIBRARY_PATTERN = re.compile(r"(/[^\s]+\.so[^\s]*)")


def _copy_binary_and_libraries(root: Path, binary: str) -> None:
    if not os.path.exists(binary):
        return
    real = os.path.realpath(binary)
    target = root / binary.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(real, target)
    try:
        completed = subprocess.run(
            ["ldd", real], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return
    for line in completed.stdout.splitlines():
        match = _LIBRARY_PATTERN.search(line)
        if match is None:
            continue
        library = match.group(1)
        if not os.path.exists(library):
            continue
        library_target = root / library.lstrip("/")
        if library_target.exists():
            continue
        library_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(os.path.realpath(library), library_target)


def _build_rootfs(root: Path) -> None:
    for name in ("proc", "dev", "tmp", "work"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for binary in _ROOTFS_BINARIES:
        _copy_binary_and_libraries(root, binary)


@pytest.fixture(scope="module")
def bwrap_executable() -> str:
    if not IS_LINUX:
        pytest.skip("Linux bubblewrap backend requires Linux")
    executable = shutil.which("bwrap")
    if executable is None:
        pytest.skip("bubblewrap (bwrap) is not installed in this environment")
    return executable


@pytest.fixture(scope="module")
def rootfs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not IS_LINUX:
        pytest.skip("Linux bubblewrap backend requires Linux")
    root = tmp_path_factory.mktemp("sandbox-rootfs") / "rootfs"
    _build_rootfs(root)
    return root


@pytest.fixture(scope="module")
def real_backend(bwrap_executable: str) -> BubblewrapBackend:
    return BubblewrapBackend(bwrap_executable)


@pytest.fixture(scope="module")
def sandbox_runner_factory(rootfs: Path, real_backend: BubblewrapBackend):
    allowlist = frozenset({"PATH", "HOME", "LANG", "SANDBOX_TEST"})

    def make_runner(**overrides: object) -> SandboxRunner:
        policy = SandboxPolicy(
            runtime_root=rootfs,
            environment_allowlist=allowlist,
            **overrides,  # type: ignore[arg-type]
        )
        return SandboxRunner(policy, backend=real_backend)

    return make_runner


def _run_real(
    sandbox_runner_factory, command: str, *arguments: str, **overrides: object
) -> SandboxResult:
    request = SandboxRequest(command=command, arguments=arguments)
    return sandbox_runner_factory(**overrides).run(request)


def _run_real_request(sandbox_runner_factory, request: SandboxRequest, **overrides: object):
    return sandbox_runner_factory(**overrides).run(request)


def test_real_backend_runs_command(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/sh", "-c", "echo hello")
    assert result.backend == SANDBOX_BACKEND_BUBBLEWRAP
    assert result.exit_code == 0
    assert result.stdout == b"hello\n"
    assert result.succeeded is True


def test_real_backend_passes_arguments_without_shell(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/echo",
        "a b",
        "$(id)",
        "; rm -rf /",
        "`id`",
    )
    assert result.exit_code == 0
    assert result.stdout == b"a b $(id) ; rm -rf / `id`\n"


def test_real_backend_passes_stdin(sandbox_runner_factory) -> None:
    request = SandboxRequest(command="/bin/cat", stdin=b"input-data")
    result = _run_real_request(sandbox_runner_factory, request)
    assert result.exit_code == 0
    assert result.stdout == b"input-data"


def test_real_backend_exposes_read_only_input_files(sandbox_runner_factory) -> None:
    request = SandboxRequest(
        command="/bin/cat",
        arguments=("/work/data.txt",),
        input_files=(SandboxInputFile(name="data.txt", content=b"payload"),),
    )
    result = _run_real_request(sandbox_runner_factory, request)
    assert result.exit_code == 0
    assert result.stdout == b"payload"
    overwrite = SandboxRequest(
        command="/bin/sh",
        arguments=("-c", "echo changed > /work/data.txt"),
        input_files=(SandboxInputFile(name="data.txt", content=b"payload"),),
    )
    result = _run_real_request(sandbox_runner_factory, overwrite)
    assert result.exit_code != 0


def test_real_backend_environment_is_explicit_allowlist(
    sandbox_runner_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_SANDBOX_HOST_SECRET", "host-secret-value")
    request = SandboxRequest(
        command="/usr/bin/env",
        environment={"SANDBOX_TEST": "value", "PATH": "/bin:/usr/bin"},
    )
    result = _run_real_request(sandbox_runner_factory, request)
    assert result.exit_code == 0
    lines = result.stdout.decode().splitlines()
    assert "SANDBOX_TEST=value" in lines
    assert "PATH=/bin:/usr/bin" in lines
    assert not any("AGENT_SANDBOX_HOST_SECRET" in line for line in lines)
    assert set(lines) <= {"SANDBOX_TEST=value", "PATH=/bin:/usr/bin", "PWD=/work"}


def test_real_backend_rejects_environment_outside_allowlist(sandbox_runner_factory) -> None:
    request = SandboxRequest(command="/usr/bin/env", environment={"UNLISTED": "value"})
    with pytest.raises(SandboxRequestError):
        _run_real_request(sandbox_runner_factory, request)


def test_real_backend_host_filesystem_is_not_visible(sandbox_runner_factory, rootfs: Path) -> None:
    host_secret = rootfs.parent / "host-secret.txt"
    host_secret.write_text("host-secret", encoding="utf-8")
    result = _run_real(sandbox_runner_factory, "/bin/ls", "/")
    assert result.exit_code == 0
    entries = set(result.stdout.decode().split())
    assert "proc" in entries
    assert "work" in entries
    assert "home" not in entries
    assert "root" not in entries
    assert "etc" not in entries
    for path in ("/home", "/root", "/etc/passwd", "/host-secret.txt", "/tmp/../host-secret.txt"):
        probe = _run_real(sandbox_runner_factory, "/bin/ls", path)
        assert probe.exit_code != 0, path


def test_real_backend_runtime_root_is_read_only(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/touch", "/bin/newfile")
    assert result.exit_code != 0
    assert b"Read-only file system" in result.stderr
    result = _run_real(sandbox_runner_factory, "/bin/sh", "-c", "echo x > /work/../bin/x")
    assert result.exit_code != 0


def test_real_backend_writable_storage_is_ephemeral(sandbox_runner_factory, rootfs: Path) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "echo data > /work/file && cat /work/file && echo tmp > /tmp/file && cat /tmp/file",
    )
    assert result.exit_code == 0
    assert result.stdout == b"data\ntmp\n"
    assert list((rootfs / "work").iterdir()) == []
    assert list((rootfs / "tmp").iterdir()) == []


def test_real_backend_tmpfs_size_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "dd if=/dev/zero of=/tmp/big bs=1M count=4 2>/dev/null; /usr/bin/stat -c %s /tmp/big",
        writable_tmp_bytes=1024 * 1024,
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == b"1048576"


def test_real_backend_work_storage_size_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "dd if=/dev/zero of=/work/big bs=1M count=4 2>/dev/null; /usr/bin/stat -c %s /work/big",
        writable_work_bytes=1024 * 1024,
        max_file_size_bytes=16 * 1024 * 1024,
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == b"1048576"


def test_real_backend_network_is_unavailable(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/bash", "-c", "exec 3<>/dev/tcp/1.1.1.1/80")
    assert result.exit_code != 0
    assert b"Network is unreachable" in result.stderr or b"Connection refused" in result.stderr
    loopback = _run_real(sandbox_runner_factory, "/bin/bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/80")
    assert loopback.exit_code != 0
    interfaces = _run_real(sandbox_runner_factory, "/bin/sh", "-c", "tail -n +3 /proc/net/dev")
    assert interfaces.exit_code == 0
    assert interfaces.stdout.decode().count(":") == 1
    assert "lo:" in interfaces.stdout.decode()


def test_real_backend_host_processes_are_not_visible(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "ls /proc | grep -cE '^[0-9]+$'; cat /proc/1/cmdline | tr '\\0' ' '",
    )
    assert result.exit_code == 0
    lines = result.stdout.decode().splitlines()
    assert int(lines[0]) <= 5
    assert "/bin/sh" in lines[1]
    assert "systemd" not in lines[1]


def test_real_backend_has_no_new_privileges_and_no_capabilities(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "grep -E '^(NoNewPrivs|CapEff|CapPrm|CapBnd):' /proc/self/status; /usr/bin/id -u",
    )
    assert result.exit_code == 0
    output = result.stdout.decode()
    assert "NoNewPrivs:\t1" in output
    assert "CapEff:\t0000000000000000" in output
    assert "CapPrm:\t0000000000000000" in output
    assert "CapBnd:\t0000000000000000" in output
    assert output.strip().splitlines()[-1] == str(SANDBOX_UID)


def test_real_backend_nested_user_namespaces_are_disabled(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/usr/bin/unshare", "-U", "/usr/bin/true")
    assert result.exit_code != 0


def test_real_backend_cpu_limit_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "while :; do :; done",
        max_cpu_seconds=1,
        max_wall_time_seconds=10,
    )
    assert result.timed_out is False
    assert result.exit_code != 0 or result.termination_signal is not None
    assert result.duration_seconds < 6


def test_real_backend_memory_limit_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/bash",
        "-c",
        "a=(); while :; do a+=($(head -c 2000000 /dev/zero | tr '\\0' x)); done",
        max_memory_bytes=64 * 1024 * 1024,
        max_wall_time_seconds=10,
    )
    assert result.timed_out is False
    assert result.exit_code != 0 or result.termination_signal is not None
    assert result.duration_seconds < 8


def test_real_backend_process_limit_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/bash", "-c", "ulimit -u", max_processes=8)
    assert result.exit_code == 0
    assert result.stdout.strip() == b"8"
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("the kernel exempts the root user from RLIMIT_NPROC enforcement")
    fork = _run_real(
        sandbox_runner_factory,
        "/bin/bash",
        "-c",
        "for i in $(seq 1 30); do sleep 2 & done; echo done",
        max_processes=8,
        max_wall_time_seconds=10,
    )
    assert b"fork" in fork.stderr or b"Resource temporarily unavailable" in fork.stderr


def test_real_backend_file_size_limit_is_enforced(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "dd if=/dev/zero of=/work/big bs=1M count=4 2>/dev/null; /usr/bin/stat -c %s /work/big",
        max_file_size_bytes=1024 * 1024,
        writable_work_bytes=16 * 1024 * 1024,
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == b"1048576"


def test_real_backend_output_is_bounded(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/usr/bin/yes",
        max_output_bytes=4096,
        max_wall_time_seconds=10,
    )
    assert len(result.stdout) == 4096
    assert result.stdout_truncated is True
    assert result.output_limit_exceeded is True
    assert result.timed_out is False
    assert result.duration_seconds < 6


def test_real_backend_stderr_is_bounded(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "yes >&2",
        max_output_bytes=2048,
        max_wall_time_seconds=10,
    )
    assert len(result.stderr) == 2048
    assert result.stderr_truncated is True
    assert result.output_limit_exceeded is True
    assert result.timed_out is False


def _leftover_processes(marker: str) -> list[str]:
    leftovers: list[str] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return leftovers
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            environ = (entry / "environ").read_bytes()
        except OSError:
            continue
        if marker.encode() in environ:
            leftovers.append(entry.name)
    return leftovers


def test_real_backend_timeout_kills_process_tree(sandbox_runner_factory) -> None:
    marker = f"agent-sandbox-marker-{uuid.uuid4().hex}"
    request = SandboxRequest(
        command="/bin/sh",
        arguments=("-c", "sleep 30 & sleep 30"),
        environment={"SANDBOX_TEST": marker},
    )
    result = _run_real_request(
        sandbox_runner_factory, request, max_wall_time_seconds=1, max_cpu_seconds=30
    )
    assert result.timed_out is True
    assert result.exit_code is None
    assert result.duration_seconds < 6
    time.sleep(0.2)
    assert _leftover_processes(marker) == []


def test_real_backend_cancellation_kills_process_tree(sandbox_runner_factory) -> None:
    marker = f"agent-sandbox-marker-{uuid.uuid4().hex}"
    request = SandboxRequest(
        command="/bin/sh",
        arguments=("-c", "sleep 30 & sleep 30"),
        environment={"SANDBOX_TEST": marker},
    )
    runner = sandbox_runner_factory(max_wall_time_seconds=30)
    cancel = threading.Event()
    outcome: dict[str, SandboxResult] = {}

    def run() -> None:
        outcome["result"] = runner.run(request, cancel=cancel)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.5)
    cancel.set()
    thread.join(timeout=15)
    assert "result" in outcome
    result = outcome["result"]
    assert result.cancelled is True
    assert result.timed_out is False
    assert result.exit_code is None
    assert result.duration_seconds < 6
    time.sleep(0.2)
    assert _leftover_processes(marker) == []


def test_real_backend_reports_exit_code(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/sh", "-c", "exit 7")
    assert result.exit_code == 7
    assert result.succeeded is False


def test_real_backend_reports_signal_exit(sandbox_runner_factory) -> None:
    result = _run_real(sandbox_runner_factory, "/bin/sh", "-c", "kill -TERM $$")
    assert result.exit_code == 128 + signal.SIGTERM
    assert result.succeeded is False


def test_real_backend_cleans_up_input_directory(
    sandbox_runner_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[Path] = []
    real_mkdtemp = sandbox_module.tempfile.mkdtemp

    def recording_mkdtemp(*args: object, **kwargs: object) -> str:
        path = real_mkdtemp(*args, **kwargs)
        created.append(Path(path))
        return path

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", recording_mkdtemp)
    request = SandboxRequest(
        command="/bin/cat",
        arguments=("/work/data.txt",),
        input_files=(SandboxInputFile(name="data.txt", content=b"payload"),),
    )
    result = _run_real_request(sandbox_runner_factory, request)
    assert result.exit_code == 0
    assert result.stdout == b"payload"
    assert len(created) == 1
    assert not created[0].exists()


def test_real_backend_verify_fails_without_limit_helper(tmp_path: Path, real_backend) -> None:
    root = _make_runtime_root(tmp_path)
    policy = SandboxPolicy(runtime_root=root)
    with pytest.raises(SandboxConfigurationError):
        real_backend.verify(policy)


def test_real_backend_verify_fails_when_bwrap_missing(policy: SandboxPolicy) -> None:
    backend = BubblewrapBackend(executable="/nonexistent/bwrap")
    with pytest.raises(SandboxBackendUnavailableError):
        backend.verify(policy)


def test_real_backend_unsupported_backend_denies(policy: SandboxPolicy) -> None:
    backend = UnsupportedSandboxBackend("linux")
    with pytest.raises(SandboxUnsupportedPlatformError):
        backend.verify(policy)


_SETSID_SCRIPT = (
    "setsid sleep 30 & child=$!; sleep 0.3; "
    "awk '{print \"child\", $5, $6}' /proc/$child/stat 2>/dev/null; "
    "awk '{print \"shell\", $5, $6}' /proc/self/stat; "
    "sleep 30"
)


def _setsid_request(marker: str) -> SandboxRequest:
    return SandboxRequest(
        command="/bin/sh",
        arguments=("-c", _SETSID_SCRIPT),
        environment={"SANDBOX_TEST": marker},
    )


def _assert_descendant_left_process_group(result: SandboxResult) -> None:
    lines = result.stdout.decode().splitlines()
    child = next(line for line in lines if line.startswith("child "))
    shell = next(line for line in lines if line.startswith("shell "))
    assert child.split()[1:] != shell.split()[1:]
    assert len(child.split()) == 3


def test_real_backend_timeout_kills_descendant_in_new_session(sandbox_runner_factory) -> None:
    marker = f"agent-sandbox-marker-{uuid.uuid4().hex}"
    result = _run_real_request(
        sandbox_runner_factory,
        _setsid_request(marker),
        max_wall_time_seconds=1.5,
        max_cpu_seconds=30,
    )
    assert result.timed_out is True
    assert result.exit_code is None
    _assert_descendant_left_process_group(result)
    time.sleep(0.2)
    assert _leftover_processes(marker) == []


def test_real_backend_cancellation_kills_descendant_in_new_session(
    sandbox_runner_factory,
) -> None:
    marker = f"agent-sandbox-marker-{uuid.uuid4().hex}"
    runner = sandbox_runner_factory(max_wall_time_seconds=30)
    cancel = threading.Event()
    outcome: dict[str, SandboxResult] = {}

    def run() -> None:
        outcome["result"] = runner.run(_setsid_request(marker), cancel=cancel)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(1.0)
    cancel.set()
    thread.join(timeout=15)
    assert "result" in outcome
    result = outcome["result"]
    assert result.cancelled is True
    assert result.timed_out is False
    assert result.exit_code is None
    _assert_descendant_left_process_group(result)
    time.sleep(0.2)
    assert _leftover_processes(marker) == []


def test_real_backend_combined_output_is_bounded(sandbox_runner_factory) -> None:
    result = _run_real(
        sandbox_runner_factory,
        "/bin/sh",
        "-c",
        "yes out & yes err >&2 & wait",
        max_output_bytes=4096,
        max_wall_time_seconds=10,
    )
    assert len(result.stdout) + len(result.stderr) <= 4096
    assert result.output_limit_exceeded is True
    assert result.timed_out is False
    assert result.duration_seconds < 6


def test_real_backend_descriptor_binding_ignores_path_replacement(
    rootfs: Path, real_backend: BubblewrapBackend, tmp_path: Path
) -> None:
    policy = SandboxPolicy(runtime_root=rootfs, environment_allowlist=frozenset({"PATH"}))
    request = SandboxRequest(
        command="/bin/sh",
        arguments=("-c", "ls /; cat /bin/sh >/dev/null && echo sh-ok"),
    )
    descriptor = os.open(rootfs, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    moved = rootfs.with_name("rootfs-moved")
    try:
        argv = real_backend.build_argv(policy, request, None, descriptor)
        assert f"/proc/self/fd/{descriptor}" in argv
        rootfs.rename(moved)
        rootfs.symlink_to(tmp_path, target_is_directory=True)
        completed = subprocess.run(
            argv,
            pass_fds=(descriptor,),
            capture_output=True,
            text=True,
            timeout=15,
            env={},
            check=False,
        )
        assert completed.returncode == 0
        assert "sh-ok" in completed.stdout
        assert "bin" in completed.stdout.split()
    finally:
        if rootfs.is_symlink():
            rootfs.unlink()
        moved.rename(rootfs)
        os.close(descriptor)


def test_real_backend_runtime_root_replacement_fails_closed(
    rootfs: Path, real_backend: BubblewrapBackend, tmp_path: Path
) -> None:
    policy = SandboxPolicy(runtime_root=rootfs)
    runner = SandboxRunner(policy, backend=real_backend)
    moved = rootfs.with_name("rootfs-moved")
    rootfs.rename(moved)
    try:
        rootfs.symlink_to(tmp_path, target_is_directory=True)
        with pytest.raises(SandboxIsolationError):
            runner.run(SandboxRequest(command="/bin/sh", arguments=("-c", "echo should-not-run")))
    finally:
        if rootfs.is_symlink():
            rootfs.unlink()
        moved.rename(rootfs)
