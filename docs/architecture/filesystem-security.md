# Filesystem Access Gateway

**Status:** Implemented for Phase 6 task `p6-filesystem`, pending exact-SHA validation and review.
**Scope:** A controlled application-level filesystem boundary that restricts operations to
explicitly configured roots and requires operation-specific authorization through the existing
Permission Model before any filesystem access. It is not OS-level sandboxing or process
isolation; that belongs to `p6-sandbox`.

## Filesystem roots

`FilesystemRoot` in `src/agent/filesystem.py` is an immutable configuration value with:

- `root_id`: a restrictive identifier matching `^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$`, at most 64
  characters. Duplicate identifiers are rejected when a gateway is created.
- `path`: an absolute, canonical directory path. The path must already exist, must identify a
  directory (not a regular file or special object), and must not itself be a symlink or reparse
  point. The stored path is the canonical real path.
- Filesystem identity: the root's `st_dev` and `st_ino` are recorded at configuration time. After
  the root descriptor is opened, `fstat` must match the recorded identity; a replaced root
  directory fails closed with `FilesystemOperationError`.

Roots are never created automatically, and the configured root set cannot change after gateway
initialization (`root_ids` returns an immutable tuple). Every request must explicitly name its
`root_id`; there is no implicit root selection or fallback to another root. Public results and
exception messages never include physical host paths.

## Permission integration

The gateway uses the existing Permission Model in `src/agent/permissions.py` without changing its
general scope semantics. Required permission identifiers:

- `filesystem.read`
- `filesystem.list`
- `filesystem.write`
- `filesystem.mkdir`

Each requirement uses the exact scope kind `filesystem_root` with the selected `root_id` as the
scope value. The gateway maps an explicitly selected relative path to its selected root
capability; this is a filesystem-specific capability boundary, not permission inheritance or
wildcard access.

Every operation independently authorizes the requesting Agent identity, the exact operation
permission, the exact root scope, the supplied grants and policy, and the current time against
grant validity. The clock is injectable and must return a timezone-aware `datetime`. Authorization
happens before any filesystem access: the gateway does not inspect, read, create, list, or modify
the requested target before authorization succeeds.

Fail-closed behavior: missing permission, expired permission, a grant bound to another Agent, a
wrong scope kind or value, an unknown root, a malformed policy, an authorization exception, a
naive or invalid clock value, a clock failure, or any inability to establish authorization raises
`FilesystemAuthorizationError` (or `FilesystemRootNotFoundError` for an unknown root). Denied
operations are never converted into empty successful results.

## Public operations

| Operation | Permission | Semantics |
| --- | --- | --- |
| `read_file(agent_id, root_id, relative_path) -> bytes` | `filesystem.read` | Reads one regular file inside the selected root and returns its bytes. Directories and special files are rejected. |
| `list_directory(agent_id, root_id, relative_path) -> list[str]` | `filesystem.list` | Lists entry names (not host paths) of one directory inside the selected root, deterministically sorted. `""` or `"."` selects the root itself. Symlink entries are excluded. |
| `write_file(agent_id, root_id, relative_path, content, *, overwrite=False)` | `filesystem.write` | Writes bytes to one regular file. Existing files are replaced only when `overwrite=True`; otherwise an existing target is rejected and its content is left unchanged. Missing parent directories are not created. |
| `create_directory(agent_id, root_id, relative_path)` | `filesystem.mkdir` | Creates exactly one directory level. The parent must already exist and the target must not exist. |

No delete, recursive delete, move, rename, or symlink-creation operation is exposed.

## Path validation and containment

All operation paths are relative to the explicitly selected root. The gateway rejects:

- absolute POSIX paths and Windows drive-qualified or drive-relative paths;
- UNC paths;
- NUL bytes and control characters;
- `..` traversal components, `.` components, empty components, and trailing separators;
- components with characters invalid on Windows (`< > : " | ? *`), trailing spaces or dots, and
  Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`);
- empty paths for file and directory-creation operations.

Validation is platform-independent: Windows path forms are rejected on POSIX as well. Containment
is structural rather than string-based: on supported platforms the root directory is opened as a
descriptor and every component is opened relative to its already-open parent descriptor.

## Race-resistant traversal and link rejection

On platforms that expose descriptor-relative filesystem primitives (POSIX `dir_fd` operations
with `O_NOFOLLOW` and `O_DIRECTORY`):

- the configured root directory is opened descriptor-relative from the filesystem root (`/`),
  one component at a time with `O_DIRECTORY | O_NOFOLLOW`, so intermediate components of the
  absolute root path cannot be swapped for a symlink;
- each intermediate component is opened relative to the already-open parent descriptor with
  `O_DIRECTORY | O_NOFOLLOW`, so a concurrent swap of an intermediate directory for a symlink
  cannot redirect the traversal;
- the final file is opened relative to the verified parent descriptor with `O_NOFOLLOW` (and
  `O_NONBLOCK` so a FIFO cannot block the open), and the opened descriptor is checked with
  `fstat` for regular-file type;
- directory listing uses the opened directory descriptor (`os.listdir` on the descriptor plus
  `lstat` relative to it) and excludes symlink entries;
- directory creation uses `mkdir` relative to the verified parent descriptor.

A symlink anywhere in the path is rejected with `FilesystemPathError`, regardless of whether its
destination is inside or outside the root.

## Hard-link write boundary

An existing regular file inside a root can be a hard link to an inode that also has a name
outside the root. For overwrite operations the gateway opens the existing target without
truncating it, inspects the opened descriptor with `fstat`, and rejects the target when its
observed link count is greater than one. Truncation happens only after that check passes, so a
target already observed to have multiple hard links is not overwritten through this API.
Non-overwrite writes use `O_CREAT | O_EXCL` and never modify an existing inode. No hard-link
creation or management API is exposed.

The link-count check and the truncation are not atomic. A hostile concurrent local process with
sufficient filesystem permissions could create a hard link to the opened inode between the
`fstat` check and `ftruncate`. The gateway therefore does not claim complete protection against
hostile concurrent local filesystem mutation; this is the same residual TOCTOU class described
below.

## Special filesystem objects

Only regular files may be read or written. Directories, FIFOs, sockets, device files, and other
non-regular objects are rejected with `FilesystemOperationError`. Directory listing operates only
on an authorized directory inside the selected root.

## Error hierarchy and information disclosure

- `FilesystemError`: base class.
- `FilesystemRootError`: invalid root configuration; `FilesystemRootNotFoundError` for an unknown
  root selection.
- `FilesystemPathError`: invalid or unsafe relative path, or a link in the path.
- `FilesystemAuthorizationError`: authorization denied or unavailable.
- `FilesystemOperationError`: an authorized filesystem operation failed;
  `FilesystemUnsupportedPlatformError` when the platform cannot enforce the required boundary.

Public messages never include absolute host paths, OS error text, or filesystem layout details.
Underlying OS errors are not chained into public exceptions. Denied operations and filesystem
failures are never converted into empty success results.

## Platform behavior

- POSIX (Linux, macOS): all four operations are supported through descriptor-relative primitives.
  Symlink, FIFO, AF_UNIX socket, hard-link, and replacement-race tests run where the platform
  supports them.
- Windows and any platform without the required primitives (`os.supports_dir_fd` lacks `open`,
  `mkdir`, or `lstat`, `os.supports_fd` lacks `listdir`, or `O_NOFOLLOW`/`O_DIRECTORY` is
  missing): every operation fails closed with
  `FilesystemUnsupportedPlatformError` after authorization and path validation. The gateway does
  not fall back to a weaker path-based implementation. Root configuration validation (including
  Windows junction detection) still runs on Windows. A native handle-relative Windows backend is
  future work.
- All path-form validation tests are platform-independent.

## Residual TOCTOU limitations

Descriptor-relative traversal removes the intermediate-component swap window on POSIX: each
component is opened relative to an already-open parent descriptor with `O_NOFOLLOW`, and the
opened file descriptor is checked with `fstat` before use. Residual limitations remain:

- the configured root directory is opened descriptor-relative from `/`; if a component of the
  root path is replaced by a symlink, the open fails closed (`O_NOFOLLOW | O_DIRECTORY`) rather
  than following the replacement, and the opened root descriptor must match the recorded
  `st_dev`/`st_ino` identity or the operation fails closed;
- directory listing enumerates an open directory descriptor, but entries can still change during
  the listing;
- a hostile concurrent local process with write access to the root can still create, remove, or
  replace entries between operations; the gateway does not claim complete protection against a
  hostile concurrent local process.

This API is a controlled application-level access boundary, not a substitute for OS-level
sandboxing or process isolation.

## Explicitly unsupported operations and future boundaries

File deletion, directory deletion, recursive deletion, move/rename, symlink creation, arbitrary
host filesystem access, process execution, shell access, Tool/Plugin execution wiring, approval
workflows, audit integration, network access, OS sandboxing, database tables or migrations, and
new dependencies are out of scope for this task. Delivery of filesystem capabilities to Tools,
Plugins, or the Runtime belongs to later roadmap tasks.
