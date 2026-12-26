from __future__ import annotations

import os
import socket
import stat
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import agent.filesystem as filesystem_module
from agent.filesystem import (
    FILESYSTEM_LIST,
    FILESYSTEM_MKDIR,
    FILESYSTEM_READ,
    FILESYSTEM_SCOPE_KIND,
    FILESYSTEM_WRITE,
    FilesystemAuthorizationError,
    FilesystemGateway,
    FilesystemOperationError,
    FilesystemPathError,
    FilesystemRoot,
    FilesystemRootError,
    FilesystemRootNotFoundError,
    FilesystemUnsupportedPlatformError,
)
from agent.permissions import (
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
ROOT_ID = "workspace"
ALL_PERMISSIONS = (FILESYSTEM_READ, FILESYSTEM_LIST, FILESYSTEM_WRITE, FILESYSTEM_MKDIR)
requires_descriptor_ops = pytest.mark.skipif(
    not filesystem_module._SUPPORTS_DIR_FD,
    reason="descriptor-relative filesystem operations are not supported on this platform",
)


def _scope(root_id: str = ROOT_ID, kind: str = FILESYSTEM_SCOPE_KIND) -> PermissionScope:
    return PermissionScope(kind, root_id)


def _requirement(
    permission_id: str, root_id: str = ROOT_ID, kind: str = FILESYSTEM_SCOPE_KIND
) -> PermissionRequirement:
    return PermissionRequirement(permission_id, _scope(root_id, kind))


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
    expires_at: datetime | None = None,
) -> PermissionGrant:
    return PermissionGrant(
        grant_id=f"grant-{requirement.permission_id}",
        agent_id=agent_id,
        permission_id=requirement.permission_id,
        scope=requirement.scope,
        source=GrantSource.OWNER,
        grantor_id=OWNER,
        reason="Approved for the filesystem test",
        created_at=NOW - timedelta(days=1),
        expires_at=expires_at,
    )


def _all_requirements() -> tuple[PermissionRequirement, ...]:
    return tuple(_requirement(item) for item in ALL_PERMISSIONS)


def _gateway(
    root_path: Path,
    *,
    grants: list[PermissionGrant] | None = None,
    policy: PermissionPolicy | None = None,
    clock=None,
) -> FilesystemGateway:
    requirements = _all_requirements()
    return FilesystemGateway(
        [FilesystemRoot(ROOT_ID, root_path)],
        policy=policy if policy is not None else _policy(*requirements),
        grants=grants if grants is not None else [_grant(item) for item in requirements],
        clock=clock if clock is not None else (lambda: NOW),
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    directory = tmp_path / "root"
    directory.mkdir()
    return directory


def _try_symlink(target: Path, link: Path) -> bool:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        return False
    return True


# --- Root configuration -----------------------------------------------------


def test_valid_root_configuration_is_canonical_and_immutable(root: Path) -> None:
    configured = FilesystemRoot(ROOT_ID, root)
    assert configured.root_id == ROOT_ID
    assert configured.path == Path(os.path.realpath(root))
    with pytest.raises((AttributeError, TypeError)):
        configured.path = root  # type: ignore[misc]
    gateway = _gateway(root)
    assert gateway.root_ids == (ROOT_ID,)
    with pytest.raises(TypeError):
        gateway._roots["other"] = configured  # type: ignore[index]


def test_root_rejects_relative_and_missing_paths(tmp_path: Path) -> None:
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(ROOT_ID, Path("relative/dir"))
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(ROOT_ID, tmp_path / "missing")


def test_root_rejects_file_instead_of_directory(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_bytes(b"data")
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(ROOT_ID, file_path)


@pytest.mark.parametrize(
    "root_id",
    ["", "Upper", "has space", "1starts-with-digit", "a/b", "a\\b", "x" * 65, "bad..id", "a-"],
)
def test_root_rejects_invalid_identifiers(root: Path, root_id: str) -> None:
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(root_id, root)


def test_gateway_rejects_duplicate_root_identifiers(root: Path) -> None:
    requirements = _all_requirements()
    with pytest.raises(FilesystemRootError):
        FilesystemGateway(
            [FilesystemRoot(ROOT_ID, root), FilesystemRoot(ROOT_ID, root)],
            policy=_policy(*requirements),
            grants=[_grant(item) for item in requirements],
            clock=lambda: NOW,
        )


def test_root_rejects_symlink_root(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    if not _try_symlink(real, link):
        pytest.skip("symlink creation is not supported in this environment")
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(ROOT_ID, link)


# --- Successful authorized operations ---------------------------------------


@requires_descriptor_ops
def test_authorized_read_returns_bytes(root: Path) -> None:
    (root / "hello.txt").write_bytes(b"hello world")
    gateway = _gateway(root)
    assert gateway.read_file(AGENT, ROOT_ID, "hello.txt") == b"hello world"


@requires_descriptor_ops
def test_authorized_list_returns_sorted_names(root: Path) -> None:
    (root / "b.txt").write_bytes(b"b")
    (root / "a.txt").write_bytes(b"a")
    (root / "sub").mkdir()
    gateway = _gateway(root)
    assert gateway.list_directory(AGENT, ROOT_ID, "") == ["a.txt", "b.txt", "sub"]
    assert gateway.list_directory(AGENT, ROOT_ID, ".") == ["a.txt", "b.txt", "sub"]
    assert gateway.list_directory(AGENT, ROOT_ID, "sub") == []


@requires_descriptor_ops
def test_authorized_write_creates_and_overwrite_is_explicit(root: Path) -> None:
    gateway = _gateway(root)
    gateway.write_file(AGENT, ROOT_ID, "new.txt", b"first")
    assert (root / "new.txt").read_bytes() == b"first"

    with pytest.raises(FilesystemOperationError):
        gateway.write_file(AGENT, ROOT_ID, "new.txt", b"second")
    assert (root / "new.txt").read_bytes() == b"first"

    gateway.write_file(AGENT, ROOT_ID, "new.txt", b"second", overwrite=True)
    assert (root / "new.txt").read_bytes() == b"second"


@requires_descriptor_ops
def test_authorized_create_directory_creates_one_level(root: Path) -> None:
    gateway = _gateway(root)
    gateway.create_directory(AGENT, ROOT_ID, "created")
    assert (root / "created").is_dir()
    with pytest.raises(FilesystemOperationError):
        gateway.create_directory(AGENT, ROOT_ID, "created")
    with pytest.raises(FilesystemOperationError):
        gateway.create_directory(AGENT, ROOT_ID, "missing/child")


# --- Authorization failures -------------------------------------------------


def test_missing_permission_denies_and_does_not_touch_filesystem(root: Path, monkeypatch) -> None:
    (root / "file.txt").write_bytes(b"data")
    gateway = _gateway(root, grants=[])
    calls: list[object] = []
    real_open = os.open

    def spy_open(path, flags, *args, **kwargs):
        calls.append(path)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy_open)
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")
    assert calls == []


def test_expired_permission_is_denied(root: Path) -> None:
    requirements = _all_requirements()
    grants = [
        _grant(item, expires_at=NOW if item.permission_id == FILESYSTEM_READ else None)
        for item in requirements
    ]
    gateway = _gateway(root, grants=grants)
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_wrong_agent_identity_is_denied(root: Path) -> None:
    requirements = _all_requirements()
    gateway = _gateway(root, grants=[_grant(item, agent_id=OTHER_AGENT) for item in requirements])
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_wrong_permission_identifier_is_denied(root: Path) -> None:
    requirements = _all_requirements()
    grants = [_grant(item) for item in requirements if item.permission_id != FILESYSTEM_LIST]
    gateway = _gateway(root, grants=grants)
    with pytest.raises(FilesystemAuthorizationError):
        gateway.list_directory(AGENT, ROOT_ID, "")


def test_wrong_scope_kind_is_denied(root: Path) -> None:
    requirements = _all_requirements()
    grants = [_grant(_requirement(item.permission_id, kind="workspace")) for item in requirements]
    gateway = _gateway(root, grants=grants)
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_wrong_root_scope_value_is_denied(root: Path) -> None:
    requirements = _all_requirements()
    grants = [
        _grant(_requirement(item.permission_id, root_id="other-root")) for item in requirements
    ]
    gateway = _gateway(root, grants=grants)
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_unknown_root_is_rejected(root: Path) -> None:
    gateway = _gateway(root)
    with pytest.raises(FilesystemRootNotFoundError):
        gateway.read_file(AGENT, "unknown-root", "file.txt")


def test_malformed_policy_fails_closed(root: Path) -> None:
    gateway = _gateway(root, policy="not-a-policy")  # type: ignore[arg-type]
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_authorization_exception_fails_closed(root: Path, monkeypatch) -> None:
    gateway = _gateway(root)
    (root / "file.txt").write_bytes(b"data")

    def broken(**kwargs):
        raise RuntimeError("authorization backend failed")

    monkeypatch.setattr(filesystem_module, "evaluate_permissions", broken)
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_naive_clock_value_fails_closed(root: Path) -> None:
    gateway = _gateway(root, clock=lambda: datetime(2026, 12, 26, 12, 0))
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


def test_clock_failure_fails_closed(root: Path) -> None:
    def broken_clock() -> datetime:
        raise RuntimeError("clock failed")

    gateway = _gateway(root, clock=broken_clock)
    (root / "file.txt").write_bytes(b"data")
    with pytest.raises(FilesystemAuthorizationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


@requires_descriptor_ops
def test_denied_write_leaves_existing_content_unchanged(root: Path) -> None:
    (root / "keep.txt").write_bytes(b"keep")
    requirements = _all_requirements()
    grants = [_grant(item) for item in requirements if item.permission_id != FILESYSTEM_WRITE]
    gateway = _gateway(root, grants=grants)
    with pytest.raises(FilesystemAuthorizationError):
        gateway.write_file(AGENT, ROOT_ID, "keep.txt", b"changed", overwrite=True)
    assert (root / "keep.txt").read_bytes() == b"keep"
    with pytest.raises(FilesystemAuthorizationError):
        gateway.write_file(AGENT, ROOT_ID, "new.txt", b"new")
    assert not (root / "new.txt").exists()


# --- Path security ----------------------------------------------------------


@pytest.mark.parametrize(
    "relative_path",
    [
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "C:/Windows/win.ini",
        "C:file.txt",
        "\\\\server\\share\\file.txt",
        "//server/share/file.txt",
        "../outside.txt",
        "sub/../../outside.txt",
        "a/../b",
        "a\x00b",
        "a//b",
        "a/./b",
        "a/",
        "CON",
        "nul.txt",
        "file.txt:stream",
        "a*b",
        "a?b",
        "a<b",
        "a|b",
        'a"b',
        "trailing.",
        "trailing ",
        "",
        ".",
        "..",
    ],
)
def test_unsafe_relative_paths_are_rejected(root: Path, relative_path: str) -> None:
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, relative_path)


@requires_descriptor_ops
def test_root_escape_is_rejected(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "../outside.txt")
    with pytest.raises(FilesystemPathError):
        gateway.write_file(AGENT, ROOT_ID, "../outside.txt", b"changed", overwrite=True)
    assert outside.read_bytes() == b"secret"


def test_empty_path_is_rejected_for_file_operations(root: Path) -> None:
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.write_file(AGENT, ROOT_ID, "", b"data")
    with pytest.raises(FilesystemPathError):
        gateway.create_directory(AGENT, ROOT_ID, "")


# --- Symlink and reparse-point security -------------------------------------


@requires_descriptor_ops
def test_symlink_as_final_read_target_is_rejected(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    link = root / "link.txt"
    if not _try_symlink(outside, link):
        pytest.skip("symlink creation is not supported in this environment")
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "link.txt")


@requires_descriptor_ops
def test_symlink_as_final_write_target_is_rejected(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"original")
    link = root / "link.txt"
    if not _try_symlink(outside, link):
        pytest.skip("symlink creation is not supported in this environment")
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.write_file(AGENT, ROOT_ID, "link.txt", b"changed", overwrite=True)
    assert outside.read_bytes() == b"original"


@requires_descriptor_ops
def test_symlink_as_intermediate_directory_is_rejected(root: Path, tmp_path: Path) -> None:
    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "file.txt").write_bytes(b"secret")
    link_dir = root / "link-dir"
    if not _try_symlink(outside_dir, link_dir):
        pytest.skip("symlink creation is not supported in this environment")
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "link-dir/file.txt")
    with pytest.raises(FilesystemPathError):
        gateway.list_directory(AGENT, ROOT_ID, "link-dir")
    with pytest.raises(FilesystemPathError):
        gateway.write_file(AGENT, ROOT_ID, "link-dir/new.txt", b"data")
    with pytest.raises(FilesystemPathError):
        gateway.create_directory(AGENT, ROOT_ID, "link-dir/new-dir")


@requires_descriptor_ops
def test_symlink_inside_root_is_rejected_regardless_of_destination(root: Path) -> None:
    (root / "real.txt").write_bytes(b"data")
    link = root / "link.txt"
    if not _try_symlink(root / "real.txt", link):
        pytest.skip("symlink creation is not supported in this environment")
    gateway = _gateway(root)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "link.txt")


@requires_descriptor_ops
def test_listing_excludes_symlink_entries(root: Path) -> None:
    (root / "real.txt").write_bytes(b"data")
    link = root / "link.txt"
    if not _try_symlink(root / "real.txt", link):
        pytest.skip("symlink creation is not supported in this environment")
    gateway = _gateway(root)
    assert gateway.list_directory(AGENT, ROOT_ID, "") == ["real.txt"]


@requires_descriptor_ops
def test_intermediate_directory_replacement_after_root_open_is_rejected(
    root: Path, tmp_path: Path, monkeypatch
) -> None:
    (root / "sub").mkdir()
    (root / "sub" / "file.txt").write_bytes(b"inside")
    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "file.txt").write_bytes(b"secret")
    gateway = _gateway(root)
    real_open = os.open
    swapped: list[bool] = []

    def swapping_open(path, flags, *args, **kwargs):
        descriptor = real_open(path, flags, *args, **kwargs)
        if not swapped and path == root.name and "dir_fd" in kwargs:
            swapped.append(True)
            os.rename(root / "sub", root / "sub-old")
            os.symlink(outside_dir, root / "sub", target_is_directory=True)
        return descriptor

    monkeypatch.setattr(os, "open", swapping_open)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "sub/file.txt")
    assert swapped == [True]


@requires_descriptor_ops
def test_final_component_replacement_with_symlink_is_rejected(
    root: Path, tmp_path: Path, monkeypatch
) -> None:
    (root / "file.txt").write_bytes(b"original")
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    gateway = _gateway(root)
    real_open = os.open
    swapped: list[bool] = []

    def swapping_open(path, flags, *args, **kwargs):
        if not swapped and path == "file.txt" and "dir_fd" in kwargs:
            swapped.append(True)
            os.unlink(root / "file.txt")
            os.symlink(outside, root / "file.txt")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", swapping_open)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")
    assert swapped == [True]
    assert outside.read_bytes() == b"secret"

    swapped.clear()
    with pytest.raises(FilesystemPathError):
        gateway.write_file(AGENT, ROOT_ID, "file.txt", b"changed", overwrite=True)
    assert swapped == [True]
    assert outside.read_bytes() == b"secret"


def test_root_records_filesystem_identity(root: Path) -> None:
    configured = FilesystemRoot(ROOT_ID, root)
    status = os.lstat(configured.path)
    assert configured.device == status.st_dev
    assert configured.inode == status.st_ino


@requires_descriptor_ops
def test_root_parent_replacement_with_real_directory_fails_closed(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    root_dir = parent / "root"
    root_dir.mkdir()
    (root_dir / "file.txt").write_bytes(b"original")
    gateway = _gateway(root_dir)
    os.rename(parent, tmp_path / "parent-old")
    replacement_parent = tmp_path / "parent"
    replacement_parent.mkdir()
    replacement_root = replacement_parent / "root"
    replacement_root.mkdir()
    (replacement_root / "file.txt").write_bytes(b"replacement-secret")
    with pytest.raises(FilesystemOperationError) as excinfo:
        gateway.read_file(AGENT, ROOT_ID, "file.txt")
    assert "replacement-secret" not in str(excinfo.value)
    assert str(tmp_path) not in str(excinfo.value)


@requires_descriptor_ops
def test_root_identity_mismatch_fails_closed(root: Path) -> None:
    (root / "file.txt").write_bytes(b"data")
    gateway = _gateway(root)
    os.rename(root, root.parent / "root-old")
    root.mkdir()
    (root / "file.txt").write_bytes(b"replacement")
    with pytest.raises(FilesystemOperationError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


@requires_descriptor_ops
def test_root_path_replacement_with_symlink_is_rejected(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    root_dir = parent / "root"
    root_dir.mkdir()
    (root_dir / "file.txt").write_bytes(b"data")
    gateway = _gateway(root_dir)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file.txt").write_bytes(b"secret")
    os.rename(parent, tmp_path / "parent-old")
    os.symlink(outside, parent, target_is_directory=True)
    with pytest.raises(FilesystemPathError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")


@requires_descriptor_ops
def test_hard_linked_overwrite_target_is_rejected(root: Path, tmp_path: Path) -> None:
    target = root / "target.txt"
    target.write_bytes(b"original")
    alias = tmp_path / "outside-alias.txt"
    try:
        os.link(target, alias)
    except OSError:
        pytest.skip("hard link creation is not supported in this environment")
    gateway = _gateway(root)
    with pytest.raises(FilesystemOperationError):
        gateway.write_file(AGENT, ROOT_ID, "target.txt", b"changed", overwrite=True)
    assert target.read_bytes() == b"original"
    assert alias.read_bytes() == b"original"
    with pytest.raises(FilesystemOperationError):
        gateway.write_file(AGENT, ROOT_ID, "target.txt", b"changed")
    assert target.read_bytes() == b"original"
    assert alias.read_bytes() == b"original"


@requires_descriptor_ops
def test_regular_file_with_single_link_can_be_overwritten(root: Path) -> None:
    target = root / "single.txt"
    target.write_bytes(b"original")
    gateway = _gateway(root)
    gateway.write_file(AGENT, ROOT_ID, "single.txt", b"changed", overwrite=True)
    assert target.read_bytes() == b"changed"


# --- Platform fail-closed behavior ------------------------------------------


def test_capability_detection_requires_listdir_fd_support(monkeypatch) -> None:
    monkeypatch.setattr(os, "supports_fd", set())
    assert filesystem_module._detect_descriptor_support() is False


def test_platform_without_descriptor_relative_operations_fails_closed(
    root: Path, monkeypatch
) -> None:
    (root / "file.txt").write_bytes(b"data")
    gateway = _gateway(root)
    monkeypatch.setattr(filesystem_module, "_SUPPORTS_DIR_FD", False)
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.list_directory(AGENT, ROOT_ID, "")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.write_file(AGENT, ROOT_ID, "new.txt", b"data")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.create_directory(AGENT, ROOT_ID, "new-dir")
    assert not (root / "new.txt").exists()
    assert not (root / "new-dir").exists()


@pytest.mark.skipif(
    filesystem_module._SUPPORTS_DIR_FD,
    reason="platform supports descriptor-relative filesystem operations",
)
def test_unsupported_platform_operations_fail_closed(root: Path) -> None:
    (root / "file.txt").write_bytes(b"data")
    gateway = _gateway(root)
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.read_file(AGENT, ROOT_ID, "file.txt")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.list_directory(AGENT, ROOT_ID, "")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.write_file(AGENT, ROOT_ID, "new.txt", b"data")
    with pytest.raises(FilesystemUnsupportedPlatformError):
        gateway.create_directory(AGENT, ROOT_ID, "new-dir")


# --- Special filesystem objects ---------------------------------------------


@requires_descriptor_ops
def test_directory_is_rejected_for_file_read(root: Path) -> None:
    (root / "sub").mkdir()
    gateway = _gateway(root)
    with pytest.raises(FilesystemOperationError):
        gateway.read_file(AGENT, ROOT_ID, "sub")
    with pytest.raises(FilesystemOperationError):
        gateway.write_file(AGENT, ROOT_ID, "sub", b"data", overwrite=True)


@requires_descriptor_ops
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO creation is not supported")
def test_fifo_is_rejected(root: Path) -> None:
    fifo = root / "pipe"
    os.mkfifo(fifo)
    gateway = _gateway(root)
    with pytest.raises(FilesystemOperationError):
        gateway.read_file(AGENT, ROOT_ID, "pipe")
    with pytest.raises(FilesystemOperationError):
        gateway.write_file(AGENT, ROOT_ID, "pipe", b"data", overwrite=True)


@requires_descriptor_ops
@pytest.mark.skipif(sys.platform.startswith("win"), reason="AF_UNIX sockets are not available")
def test_socket_is_rejected(root: Path) -> None:
    socket_path = root / "socket"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(str(socket_path))
        gateway = _gateway(root)
        with pytest.raises(FilesystemOperationError):
            gateway.read_file(AGENT, ROOT_ID, "socket")
    finally:
        server.close()


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="Windows junction test")
def test_windows_junction_root_is_rejected(tmp_path: Path) -> None:
    import _winapi

    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    junction = tmp_path / "junction-dir"
    try:
        _winapi.CreateJunction(str(outside_dir), str(junction))
    except OSError:
        pytest.skip("junction creation is not supported in this environment")
    with pytest.raises(FilesystemRootError):
        FilesystemRoot(ROOT_ID, junction)


# --- Error handling and API surface -----------------------------------------


def test_public_errors_do_not_disclose_host_paths(root: Path, tmp_path: Path) -> None:
    gateway = _gateway(root)
    root_text = str(root)
    with pytest.raises(FilesystemOperationError) as excinfo:
        gateway.read_file(AGENT, ROOT_ID, "missing.txt")
    assert root_text not in str(excinfo.value)
    assert str(tmp_path) not in str(excinfo.value)
    with pytest.raises(FilesystemOperationError) as excinfo:
        gateway.write_file(AGENT, ROOT_ID, "missing-dir/file.txt", b"data")
    assert root_text not in str(excinfo.value)
    with pytest.raises(FilesystemRootError) as excinfo:
        FilesystemRoot(ROOT_ID, tmp_path / "missing-root")
    assert str(tmp_path) not in str(excinfo.value)


def test_filesystem_failures_are_not_empty_successes(root: Path) -> None:
    gateway = _gateway(root)
    with pytest.raises(FilesystemOperationError):
        gateway.read_file(AGENT, ROOT_ID, "missing.txt")
    with pytest.raises(FilesystemOperationError):
        gateway.list_directory(AGENT, ROOT_ID, "missing-dir")


def test_public_gateway_surface_has_no_destructive_operations() -> None:
    public = {name for name in dir(FilesystemGateway) if not name.startswith("_")}
    assert public == {
        "root_ids",
        "read_file",
        "list_directory",
        "write_file",
        "create_directory",
    }
    for forbidden in ("delete", "remove", "unlink", "rmdir", "rename", "move", "symlink"):
        assert not any(forbidden in name for name in public)


@requires_descriptor_ops
def test_written_file_is_a_regular_file(root: Path) -> None:
    gateway = _gateway(root)
    gateway.write_file(AGENT, ROOT_ID, "regular.txt", b"data")
    status = os.lstat(root / "regular.txt")
    assert stat.S_ISREG(status.st_mode)
