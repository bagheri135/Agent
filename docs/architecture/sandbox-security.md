# Sandbox Security

- Status: Implemented (p6-sandbox), pending independent security review
- Scope: `src/agent/sandbox.py`, `tests/test_sandbox.py`

## 1. Purpose

`src/agent/sandbox.py` is a fail-closed, OS-enforced execution boundary for
untrusted code and plugins. It validates an immutable policy and request,
requires an OS-level isolation backend, establishes isolation before any
untrusted instruction runs, enforces operating-system resource limits,
terminates the complete process tree on timeout, cancellation or failure, and
returns a bounded structured result.

The only production backend in this task is the Linux Bubblewrap backend
(`bubblewrap` / `bwrap`). Platforms without an implemented and validated
backend fail closed: the default backend on non-Linux platforms refuses every
execution and never falls back to an ordinary subprocess.

This module is a capability boundary only. It is **not** wired into the Agent
Runtime, Worker, Dispatch, Tool Registry, Plugin loader, Network Gateway,
Filesystem Gateway, SecretStore, human approval or audit log. It does not
enable third-party plugin execution (ADR 0007 remains in force until the
plugin phase integrates an accepted sandbox).

## 2. Trust boundary and threat model

Trusted:

- The Agent process that constructs the `SandboxPolicy` and `SandboxRequest`.
- The configured runtime root filesystem and the backend executable
  (`bwrap`, and the runtime root's `prlimit` or `bash` helper).
- The host kernel and its namespace, capability and resource-limit
  enforcement.
- `SandboxBackend` implementations. Backends are trusted code: injecting a
  backend into `SandboxRunner` is a trusted configuration decision, and an
  untrusted `SandboxRequest` cannot select or influence the backend.
  Test-only backends (such as the host-command backends used in unit tests)
  do not provide isolation and must never be used in production. Production
  code must use the verified default backend (`default_sandbox_backend()`)
  or an explicitly reviewed real isolation backend.

Untrusted:

- The command, its arguments, its standard input, its input files, and every
  process it creates inside the sandbox. Untrusted code is assumed hostile even
  when it comes from a known source.

Assumed attacker capabilities inside the sandbox:

- Arbitrary code execution as the sandbox user, including spawning processes,
  allocating memory, writing to writable storage, reading everything visible
  in the sandbox, and attempting to escape through the filesystem, network,
  process table, environment, signals, or resource exhaustion.

Out of scope for this task:

- A compromised host kernel, a malicious runtime root, a malicious `bwrap`
  binary, or a privileged local attacker who can modify the Agent process or
  its configuration.
- Side-channel attacks (timing, cache, speculative execution).
- Denial of service against the host that does not go through the sandbox's
  enforced limits (for example host-wide memory pressure from other
  processes).

## 3. Public API

All public value objects are frozen dataclasses with validated construction.

| Type | Purpose |
| --- | --- |
| `SandboxPolicy` | Immutable policy: runtime root, wall-clock, CPU, memory, process, open-file, file-size, output, input and writable-storage limits, and an explicit environment allowlist (empty by default). |
| `SandboxRequest` | Immutable request: absolute command path inside the runtime root, argument array, explicit environment mapping, bounded standard input, and read-only input files. |
| `SandboxInputFile` | Immutable named input file (single path component, bounded size). |
| `SandboxResult` | Immutable result: backend name, exit code or termination signal, bounded stdout/stderr, truncation flags, timeout/cancellation/output-limit flags, duration, and a `succeeded` property. |
| `SandboxBackend` | Abstract OS isolation mechanism (trusted code): `name`, `verify(policy)`, `build_argv(policy, request, input_directory, runtime_root_fd=None)`. |
| `BubblewrapBackend` | Production Linux backend using `bwrap`. |
| `UnsupportedSandboxBackend` | Fail-closed backend for platforms without a validated mechanism. |
| `SandboxRunner` | Validates, verifies, prepares, executes, bounds, cleans up and reports one run. |
| `default_sandbox_backend()` | Returns `BubblewrapBackend` on Linux and `UnsupportedSandboxBackend` elsewhere. |

Typed exceptions, all derived from `SandboxError`:

- `SandboxConfigurationError` — invalid policy, backend, runtime root or
  backend command.
- `SandboxRequestError` — invalid request or a request that exceeds policy
  limits.
- `SandboxUnsupportedPlatformError` — no implemented and validated backend for
  this platform.
- `SandboxBackendUnavailableError` — backend executable missing, not
  executable, unreadable version, or unsupported version.
- `SandboxIsolationError` — isolation probe failed, resource limits could not
  be established, or the backend could not start with the required limits.
- `SandboxExecutionError` — backend could not be started or input directory
  could not be prepared.
- `SandboxCleanupError` — temporary resources could not be cleaned up.

Error messages never include host filesystem paths, environment values, or
backend stderr.

## 4. Lifecycle

1. **Validate request and policy** — `SandboxRequest` and `SandboxPolicy`
   validate their own invariants at construction. `SandboxRunner.run` then
   validates policy-dependent limits: environment names must be in the policy
   allowlist, standard input must fit `max_input_bytes`, and input files must
   fit `max_input_files` and `max_input_file_bytes`.
2. **Verify runtime-root identity** — the runner re-checks that the canonical
   runtime root and its four mount points are still the pinned directories
   (same device and inode, not symlinks) and opens the runtime root directory
   once with `O_DIRECTORY | O_NOFOLLOW`, comparing the opened descriptor's
   identity with the pinned identity. Any mismatch raises
   `SandboxIsolationError` before anything is executed.
3. **Verify backend** — `backend.verify(policy)` checks the backend executable,
   its version, the runtime root's process-limit helper, and (once per backend
   instance) an isolation probe. Any failure raises and nothing is executed.
4. **Prepare isolated workspace** — input files are written to a private
   temporary directory with mode `0400`. The directory is removed on every
   exit path.
5. **Build isolated command** — `backend.build_argv` returns the exact argv
   that establishes isolation and runs the request. The Bubblewrap backend
   binds the opened runtime-root descriptor (`--ro-bind /proc/self/fd/<fd> /`)
   instead of re-resolving the path.
6. **Launch untrusted code** — the runner starts the backend with an empty
   host environment, a new session, the runtime-root descriptor passed to the
   child, and operating-system resource limits applied before `exec`.
7. **Enforce limits** — the runner reads stdout/stderr through buffers that
   share one combined byte budget, writes bounded stdin, and polls for exit,
   cancellation, output overflow and the wall-clock deadline.
8. **Terminate process tree** — on timeout, cancellation or output overflow the
   runner kills the backend's process group with `SIGKILL`; the backend's
   `--die-with-parent` and PID namespace terminate every descendant.
9. **Capture bounded result** — the combined retained stdout and stderr bytes
   are capped at `max_output_bytes`; truncation and limit flags are reported.
10. **Cleanup** — the temporary input directory is removed after success,
    failure, timeout and cancellation. Cleanup failure raises
    `SandboxCleanupError`.
11. **Return structured result** — `SandboxResult` is returned only after
    cleanup succeeds.

Isolation is configured by the backend before the untrusted command is
executed; there is no path that runs the command first and applies
restrictions afterwards.

## 5. OS isolation mechanism (Linux Bubblewrap backend)

`BubblewrapBackend.build_argv` produces:

```
bwrap
  --unshare-all --unshare-user --disable-userns --assert-userns-disabled
  --die-with-parent --new-session --clearenv
  --ro-bind /proc/self/fd/<runtime_root_fd> /
  --dev /dev
  --proc /proc
  --size <writable_tmp_bytes> --tmpfs /tmp
  --size <writable_work_bytes> --tmpfs /work
  [--ro-bind <input_dir>/<name> /work/<name> ...]
  --chdir /work
  --hostname sandbox
  --cap-drop ALL
  --uid 65534 --gid 65534
  [--setenv NAME VALUE ...]
  --
  /usr/bin/prlimit --nproc=<max_processes> -- <command> <arguments...>
```

(or, when the runtime root has no `prlimit`, `/bin/bash -c '<fixed wrapper>'
agent-sandbox <max_processes> <command> <arguments...>`).

| Control | Mechanism |
| --- | --- |
| User namespace | `--unshare-user`; the sandbox UID/GID is 65534 (`nobody`), mapped to the invoking host user. |
| Mount namespace | `--unshare-all`; the only visible filesystem is the runtime root mounted read-only at `/`, a minimal `/dev`, a fresh `/proc`, and size-limited tmpfs mounts at `/tmp` and `/work`. |
| PID namespace | `--unshare-all`; the sandbox sees only its own processes, and PID 1 is the sandboxed command. |
| Network namespace | `--unshare-all`; only a down loopback interface exists. No host sockets, no host network namespace, no route. |
| IPC and UTS namespaces | `--unshare-all`; hostname is set to `sandbox`. |
| Cgroup namespace | `--unshare-all` (best effort, as provided by Bubblewrap). |
| Nested user namespaces | `--disable-userns --assert-userns-disabled`; the sandboxed process cannot create further user namespaces. |
| Privileges | `--cap-drop ALL`, `--uid 65534 --gid 65534`, and Bubblewrap's `PR_SET_NO_NEW_PRIVS` (verified by the probe). |
| Terminal | `--new-session`; no controlling terminal, no `TIOCSTI`. |
| Process lifetime | `--die-with-parent`; the sandboxed command is killed when Bubblewrap dies, and the kernel kills the PID namespace when PID 1 exits. |
| Environment | `--clearenv` followed only by explicit `--setenv` pairs from the validated request. The host environment is never inherited. |
| Read-only runtime root | `--ro-bind /proc/self/fd/<fd> /` binds the runtime-root directory descriptor that the runner opened and validated, so Bubblewrap binds the same directory object that was checked. The runtime root must be an explicitly configured, canonical directory containing empty `proc`, `dev`, `tmp` and `work` mount-point directories. |
| Host home and credentials | Not mounted. The host home directory, `/etc`, SSH keys, cloud credentials, environment files, application configuration and SecretStore data are not part of the runtime root. |
| Input files | Bind-mounted read-only into `/work/<name>`; the workspace directory itself is a tmpfs, so input files cannot be modified, deleted or renamed. |
| Writable storage | `/tmp` and `/work` are separate tmpfs mounts with explicit `--size` limits; they disappear when the sandbox exits and never touch host disk. |
| Devices | `--dev /dev` provides only Bubblewrap's minimal device set (`null`, `zero`, `full`, `random`, `urandom`, `tty`). |

### Runtime-root integrity

- **Canonicalization** — `SandboxPolicy` resolves the configured runtime root
  with strict resolution and stores the canonical path. Symlinked ancestors
  are therefore resolved once, and re-pointing a symlink later cannot change
  the path the policy holds.
- **Component validation** — every ancestor directory of the canonical path
  must be a real directory owned by root or the current user and must not be
  group- or world-writable, except sticky directories such as `/tmp`. The
  runtime root and its `proc`, `dev`, `tmp` and `work` mount points must be
  real directories (not symlinks) owned by root or the current user and not
  group- or world-writable. The runtime root must not be the host root and
  must not contain the host home directory.
- **Identity pinning** — the device and inode of the runtime root and of each
  mount point are recorded at policy construction and re-validated before
  every execution.
- **Descriptor binding** — the runner opens the validated runtime root with
  `O_DIRECTORY | O_NOFOLLOW`, verifies the opened descriptor's device and
  inode against the pinned identity, passes the descriptor to Bubblewrap, and
  Bubblewrap binds `/proc/self/fd/<fd>` as `/`. Even if the path is replaced
  after the open, the sandbox is built from the directory object that was
  validated.
- **Limit-helper validation** — `prlimit` or `bash` must be a real regular
  file inside the runtime root; symlinked helper paths (including absolute
  symlinks that would resolve against the host) are rejected.

### Isolation probe

`BubblewrapBackend.verify` runs a fixed probe before the first execution:

```
bwrap --unshare-all --unshare-user --disable-userns --assert-userns-disabled
      --die-with-parent --new-session --clearenv
      --ro-bind / / --dev /dev --proc /proc --cap-drop ALL
      --uid 65534 --gid 65534 -- /bin/sh -c '<probe script>'
```

The probe succeeds only if, inside the sandbox:

- `NoNewPrivs` is `1`,
- `CapEff` is `0000000000000000`,
- the effective UID is `65534`, and
- `/proc/net/dev` lists exactly one interface (`lo`).

If the kernel cannot create the required namespaces, if `--disable-userns` is
unsupported, or if any probe check fails, `verify` raises
`SandboxIsolationError` and no untrusted command runs. A successful probe is
cached per backend instance; the executable, version and runtime-root helper
are re-checked on every run.

## 6. Resource limits

| Limit | Mechanism | Notes |
| --- | --- | --- |
| Wall-clock time | Runner deadline; `SIGKILL` to the backend process group | Enforced by the Agent process; the result reports `timed_out`. |
| CPU time | `RLIMIT_CPU` set before `exec` | Per process; the kernel sends `SIGXCPU`/`SIGKILL` when exceeded. The wall-clock deadline bounds the whole run. |
| Memory | `RLIMIT_AS` set before `exec` | Per-process virtual address space. |
| Processes | `RLIMIT_NPROC` set inside the sandbox by `prlimit --nproc=N` (or the fixed `bash` `ulimit -u` wrapper) | Set inside the sandbox because the kernel checks `RLIMIT_NPROC` against the invoking host user's process count when creating the user namespace. |
| Open files | `RLIMIT_NOFILE` set before `exec` | |
| File size | `RLIMIT_FSIZE` set before `exec` | Bounds any single file written in `/tmp` or `/work`. |
| Core dumps | `RLIMIT_CORE = 0` | |
| Writable storage | tmpfs `--size` for `/tmp` and `/work` | Bounds total bytes in each writable area. |
| Output size | Runner retains at most `max_output_bytes` combined bytes across stdout and stderr | Both stream readers share one budget. When the combined output exceeds the bound, the runner stops reading, kills the process group, and reports which stream was truncated and `output_limit_exceeded`. |
| Input size | Request validation against `max_input_bytes`, `max_input_files`, `max_input_file_bytes` | Rejected before any process starts. |

If a limit cannot be applied (for example the host hard limit is lower than
the policy value, or the runtime root has no process-limit helper), the run
fails closed with `SandboxIsolationError` or `SandboxConfigurationError`; the
command is not executed without the limit.

## 7. Input and output

- Arguments are passed as an array to `exec`; no shell interpolation is used
  for the command or its arguments. The optional `bash` wrapper receives the
  command and arguments as positional parameters and `exec`s them.
- The command must be an absolute path inside the runtime root using a
  restricted character set; `.` and `..` components, empty components, NUL,
  whitespace and shell metacharacters are rejected.
- Environment variables are explicit: the request may only set names in the
  policy's `environment_allowlist`, and loader/interpreter injection names
  (`LD_*`, `PYTHON*`, `BASH_ENV`, `BASH_FUNC_*`, `GCONV_PATH`,
  `GLIBC_TUNABLES`, `IFS`, and similar) are rejected even if allowlisted.
- Standard input is written from a bounded buffer and then closed.
- Standard output and standard error are read through bounded buffers; no
  unbounded buffering exists.
- Public errors never include host paths or backend stderr.

## 8. Backend prerequisites and configuration

- Linux with user namespaces enabled and a kernel that supports Bubblewrap's
  `--disable-userns` (Linux 5.12 or newer is recommended).
- `bwrap` (bubblewrap) 0.8.0 or newer on `PATH`, or an explicit executable
  path passed to `BubblewrapBackend(executable=...)`.
- A runtime root directory that:
  - is an absolute directory that does not contain the host home directory and
    is not the host root (it is canonicalized at policy construction),
  - is owned by root or the current user and is not group- or world-writable;
    its ancestor directories follow the same rule, except sticky directories
    such as `/tmp`,
  - contains empty `proc`, `dev`, `tmp` and `work` directories that are real
    directories (not symlinks), owned by root or the current user and not
    group- or world-writable,
  - contains the command to execute and its runtime dependencies, and
  - provides `/usr/bin/prlimit` or `/bin/prlimit` (preferred) or `/bin/bash`
    or `/usr/bin/bash` as a real regular file (not a symlink) to apply the
    process-count limit.
- Run the Agent as a non-root user. The kernel exempts the root user
  (`INIT_USER`) from `RLIMIT_NPROC` enforcement, so a sandbox started by root
  cannot enforce the process limit.

## 9. Unsupported platform behavior

- On non-Linux platforms `default_sandbox_backend()` returns
  `UnsupportedSandboxBackend`, whose `verify` and `build_argv` raise
  `SandboxUnsupportedPlatformError`.
- No Windows, macOS or other backend is implemented in this task. Windows
  requires a separate design and validation based on real Windows isolation
  primitives; it is not emulated with an ordinary subprocess.
- There is no automatic fallback to: an ordinary subprocess, host Python or
  shell execution, a less restrictive backend, or network-enabled execution.

## 10. Failure modes and fail-closed guarantees

| Condition | Behavior |
| --- | --- |
| Invalid policy or runtime root | `SandboxConfigurationError` at policy construction; nothing runs. |
| Untrusted runtime-root ownership or permissions | `SandboxConfigurationError` at policy construction; nothing runs. |
| Runtime root or mount point replaced after policy construction | `SandboxIsolationError` before any process starts; nothing runs. |
| Runtime root descriptor cannot be opened or does not match the pinned identity | `SandboxIsolationError`; nothing runs. |
| Symlinked limit helper | `SandboxConfigurationError`; nothing runs. |
| Invalid request or request over policy limits | `SandboxRequestError`; nothing runs. |
| Unsupported platform | `SandboxUnsupportedPlatformError`; nothing runs. |
| Backend executable missing or not executable | `SandboxBackendUnavailableError`; nothing runs. |
| Backend version unsupported or unreadable | `SandboxBackendUnavailableError`; nothing runs. |
| Runtime root lacks a process-limit helper | `SandboxConfigurationError`; nothing runs. |
| Missing namespace or kernel capability, probe failure | `SandboxIsolationError`; nothing runs. |
| Resource-limit setup failure | `SandboxIsolationError`; the run is reported as failed. |
| Backend cannot be started | `SandboxExecutionError`. |
| Input directory cannot be prepared | `SandboxExecutionError`; nothing runs. |
| Cleanup failure | `SandboxCleanupError`; the result is not reported as success. |
| Timeout, cancellation, output overflow | Process group killed with `SIGKILL`; result reports the flag and `succeeded` is false. |

## 11. Tests and execution environment

`tests/test_sandbox.py` contains:

- **Unit tests** (run on every platform, no OS isolation required): policy and
  request validation, immutability, policy-dependent limits, fail-closed
  behavior with test-only backends (including assertions that no process is
  started when verification fails), runner execution with a test-only
  host-command backend (output capture, stdin, exit codes, timeout,
  cancellation, output bounds, resource-limit application, cleanup on every
  exit path), and Bubblewrap argv construction.
- **Real-backend tests** (Linux only, skipped on other platforms or when
  `bwrap` is not installed): they build a minimal runtime root filesystem from
  the host's binaries and libraries and exercise the real Bubblewrap backend:
  command execution, argument passing without a shell, stdin, read-only input
  files, explicit environment, host filesystem invisibility, read-only runtime
  root, ephemeral writable storage, tmpfs size limits, network unavailability
  (including loopback), host process invisibility, no-new-privileges and
  dropped capabilities, unprivileged UID, disabled nested user namespaces, CPU,
  memory, process and file-size limits, output bounds, timeout and cancellation
  with process-tree termination, exit-code reporting, and cleanup.

Execution evidence for this implementation:

- Windows (host): unit tests pass; real-backend tests are skipped with the
  reason "Linux bubblewrap backend requires Linux".
- Linux Docker (`python:3.12-slim`, `bubblewrap 0.12.0`, non-root user): all
  sandbox tests pass, including every real-backend test.
- CI: the workflow installs `bubblewrap` on `ubuntu-latest` so the real-backend
  tests run there. If the CI environment cannot run them, the report must say
  so and identify the missing capability; skipped real-backend tests are never
  reported as passed.

## 12. Known limitations and residual risks

- A namespace/container sandbox is **not** a virtual machine. It shares the
  host kernel; a kernel vulnerability, a Bubblewrap vulnerability, or a
  misconfigured runtime root can defeat it. It does not eliminate all
  kernel/runtime vulnerabilities and does not claim complete protection
  against every host compromise.
- The runtime root is trusted input. If it contains host credentials, host
  configuration or writable host paths, the sandbox exposes them read-only.
- `RLIMIT_CPU`, `RLIMIT_AS` and `RLIMIT_NPROC` are per-user or per-process
  limits, not aggregate cgroup limits. The wall-clock deadline bounds total
  run time; there is no cgroup CPU or memory accounting in this task.
- `RLIMIT_NPROC` is not enforced by the kernel for the root user; the sandbox
  must be run as a non-root user for the process limit to be effective.
- Output that exceeds `max_output_bytes` terminates the run; a program that
  legitimately prints more than the configured bound is killed and reported as
  truncated.
- The isolation probe uses the host's `/bin/sh` with a read-only bind of `/`
  to verify namespace, capability and no-new-privileges behavior. It runs a
  fixed trusted script, never untrusted input.
- No seccomp syscall allowlist beyond Bubblewrap's own filters is added; the
  sandbox relies on namespaces, capability dropping, no-new-privileges and
  resource limits.
- No GPU, device passthrough, or host socket access is provided.
- Windows and macOS have no backend in this task.

## 13. Relationship to future work

This task delivers an independently testable security capability. The
following remain separate, unauthorized tasks:

- Integration with the Agent Runtime, Worker, Dispatch, Tool Registry or
  Plugin loader (Phase 11 plugin isolation).
- Human approval (`p6-approval`) and audit log (`p6-audit`).
- Network allowlisting inside the sandbox or integration with the Network
  Gateway.
- Filesystem Gateway integration, secret injection, or database models.
- A Windows isolation backend based on real Windows primitives.
