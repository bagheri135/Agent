# Disaster Recovery & Operations Runbook (Phase 13)

This runbook covers automated backup, verified restore, cross-platform portability (Windows, WSL, Ubuntu), safe upgrades with rollback, and common failure scenarios for the Agent platform.

## 1. Automated Backups (`p13-backup`)
- Use `agent.operations.create_backup(...)` to snapshot:
  - SQLite database via online `sqlite3.Connection.backup()` (safe while running).
  - Configuration files (`config_paths`) and essential runtime data (`data_paths`).
  - `manifest.json` with SHA-256 checksums for every archived file.
- Retain recent snapshots automatically with `prune_backups(backup_dir, keep_last=7)`.

## 2. Verified Restore (`p13-restore`)
1. Always validate an archive before extraction: `verify_backup(archive_path)`.
2. Extract only when `result.valid is True` via `restore_backup(archive_path, target_dir, overwrite=False)`.
3. Path traversal (`..`) and absolute paths are rejected automatically.

## 3. Cross-Platform Portability (`p13-portability`)
- Archives store POSIX-normalized relative paths (`normalize_portable_path`), allowing backups created on **Windows** (`C:\Projects\Agent`) to be restored directly on **WSL** (`/mnt/c/...`) or **Ubuntu** without path breakage.
- Use `export_sqlite_tables_json(db_path)` when migrating data between SQLite and PostgreSQL or another database engine.

## 4. Safe Upgrades & Rollback (`p13-upgrade`)
- Run upgrades through `SafeUpgradeManager.run_upgrade(...)`.
- A `pre-upgrade-<version>` backup is created automatically before calling `upgrade_fn()`.
- If `upgrade_fn()` raises or `health_check_fn()` returns `False`, the pre-upgrade snapshot is restored automatically with `overwrite=True`.

## 5. Failure Scenarios & Recovery Playbook
| Scenario | Detection | Immediate Action |
|---|---|---|
| Corrupted SQLite DB | `database: unavailable` on `/api/v1/metrics` | Stop workers, verify latest backup (`verify_backup`), restore into clean path, verify `/health`. |
| Failed upgrade / migration | `UpgradeResult(succeeded=False, rolled_back=True)` | Confirm rollback succeeded, inspect error log, fix migration step before retrying. |
| Disk full | `disk_usage_high` alert in `/api/v1/observability/alerts` | Run `prune_backups`, archive old logs, verify free disk > 15%. |
| Stuck / long-running workers | `long_running_executions_high` alert | Inspect `/api/v1/observability/failures`, drain affected worker, review timeout policy. |
| Model provider outage | Repeated fallback errors in `ModelUsageTracker` | Verify local Ollama `/api/tags`, switch primary config in `AgentModelRouter`. |

## 6. Capacity & Scale Validation (`p13-scale`)
- Run `run_capacity_benchmark(worker_fn, items=..., concurrency=...)` before raising worker concurrency limits to capture `throughput_per_sec`, `p50_ms`, `p95_ms`, and `max_ms`.
