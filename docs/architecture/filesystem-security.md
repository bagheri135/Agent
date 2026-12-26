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
| `list_directory(agent_id, root_id, relative_path) -> list[str]` | `filesystem.list` | Lists entry names (not host paths) of one directory inside the selected root, deterministically sorted. `""` or `"."` selects the root itself. Symlink and reparse-point entries are excluded. |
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
- empty paths for file and directory-creation operations;
- paths that resolve outside the selected root.

Validation is platform-independent: Windows path forms are rejected on POSIX as well. Containment
is verified by resolving the target and checking that it is the root or a descendant of the root;
a string prefix check is not used.

## Symlink and reparse-point rejection

Every existing path component between the configured root and the requested target is inspected
with `lstat`. A symlink, Windows junction, or other reparse point anywhere in the path is rejected
with `FilesystemPathError`, regardless of whether its destination is inside or outside the root.
Directory listings exclude symlink and reparse-point entries. Where the platform supports it, the
final open uses `O_NOFOLLOW` and the opened descriptor is re-checked with `fstat` to confirm a
regular file.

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
- `FilesystemOperationError`: an authorized filesystem operation failed.

Public messages never include absolute host paths, OS error text, or filesystem layout details.
Underlying OS errors are not chained into public exceptions. Denied operations and filesystem
failures are never converted into empty success results.

## Platform behavior

- Windows: symlinks and junctions/reparse points are rejected; the native junction test runs on
  Windows. Symlink creation tests skip when the environment cannot create symlinks.
- POSIX (Linux, macOS): symlink, FIFO, and AF_UNIX socket tests run where the platform supports
  them; they skip only when the capability is genuinely unavailable.
- All path-form validation tests are platform-independent.

## Residual TOCTOU limitations

Path validation and link inspection happen before the filesystem operation. A hostile concurrent
local process could still replace a checked path component between the check and the open, create
or remove entries during a listing, or race a directory creation. `O_NOFOLLOW` and `fstat`
re-checks reduce the final-component risk where the platform supports them, but the gateway does
not claim complete protection against a hostile concurrent local process. This API is a
controlled application-level access boundary, not a substitute for OS-level sandboxing or process
isolation.

## Explicitly unsupported operations and future boundaries

File deletion, directory deletion, recursive deletion, move/rename, symlink creation, arbitrary
host filesystem access, process execution, shell access, Tool/Plugin execution wiring, approval
workflows, audit integration, network access, OS sandboxing, database tables or migrations, and
new dependencies are out of scope for this task. Delivery of filesystem capabilities to Tools,
Plugins, or the Runtime belongs to later roadmap tasks.
