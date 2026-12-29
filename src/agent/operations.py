"""Backup, restore, portability, migration, safe upgrade/rollback, and scale tools (Phase 13)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

_MANIFEST_NAME = "manifest.json"
_WSL_MNT_RE = re.compile(r"^/mnt/([a-zA-Z])/(.*)$")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class OperationsError(RuntimeError):
    """Base error for backup, restore, migration, and upgrade operations."""


class BackupVerificationError(OperationsError):
    """Raised when a backup archive fails integrity or safety validation."""


class MigrationError(OperationsError):
    """Raised when a config or schema migration cannot be completed."""


class UpgradeRollbackError(OperationsError):
    """Raised when an upgrade fails and rollback is triggered or fails."""


# ---------------------------------------------------------------------------
# p13-portability: Cross-platform path normalization (Windows / WSL / Linux)
# ---------------------------------------------------------------------------


def normalize_portable_path(raw_path: str) -> str:
    """Normalize Windows, WSL, or POSIX paths into safe relative POSIX paths."""
    text = raw_path.strip().replace("\\", "/")
    wsl_match = _WSL_MNT_RE.match(text)
    if wsl_match:
        text = wsl_match.group(2)
    # Strip Windows drive prefix (e.g. C:/...)
    if len(text) >= 2 and text[1] == ":" and text[0].isalpha():
        text = text[2:]
    text = text.lstrip("/")
    pure = PurePosixPath(text)
    parts = [p for p in pure.parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise BackupVerificationError(f"Unsafe path traversal detected: '{raw_path}'.")
    if not parts:
        raise BackupVerificationError(f"Empty portable path derived from: '{raw_path}'.")
    return "/".join(parts)


# ---------------------------------------------------------------------------
# p13-backup & p13-restore: Consistent backup, verification, and restore
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BackupVerificationResult:
    """Outcome of verifying a backup archive's manifest and SHA-256 checksums."""

    valid: bool
    archive_path: str
    app_version: str
    file_count: int
    errors: tuple[str, ...] = ()


def _snapshot_sqlite(source_db: Path, target_db: Path) -> None:
    src = sqlite3.connect(str(source_db))
    dst = sqlite3.connect(str(target_db))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def create_backup(
    backup_dir: str | Path,
    *,
    db_path: str | Path | None = None,
    config_paths: Sequence[str | Path] = (),
    data_paths: Sequence[str | Path] = (),
    app_version: str = "0.1.0",
    label: str = "backup",
    metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Create a portable, SHA-256-verified zip backup of DB, configs, and data."""
    out_dir = Path(backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _utc_now().strftime("%Y%m%dT%H%M%SZ")
    safe_label = re.sub(r"[^A-Za-z0-9._-]+", "_", label).strip("_") or "backup"
    archive_path = out_dir / f"{safe_label}-{stamp}.zip"
    counter = 1
    while archive_path.exists():
        archive_path = out_dir / f"{safe_label}-{stamp}-{counter}.zip"
        counter += 1

    checksums: dict[str, str] = {}
    entries: list[tuple[str, bytes]] = []

    with tempfile.TemporaryDirectory() as tmp:
        if db_path is not None:
            src_db = Path(db_path)
            if not src_db.exists():
                raise OperationsError(f"Database file not found: {src_db}")
            snap_db = Path(tmp) / "database.sqlite"
            _snapshot_sqlite(src_db, snap_db)
            raw = snap_db.read_bytes()
            arc_name = "db/database.sqlite"
            entries.append((arc_name, raw))
            checksums[arc_name] = _sha256_bytes(raw)

        for category, paths in (("configs", config_paths), ("data", data_paths)):
            for item in paths:
                p = Path(item)
                if not p.exists():
                    continue
                if p.is_file():
                    raw = p.read_bytes()
                    arc_name = normalize_portable_path(f"{category}/{p.name}")
                    entries.append((arc_name, raw))
                    checksums[arc_name] = _sha256_bytes(raw)
                elif p.is_dir():
                    for child in sorted(p.rglob("*")):
                        if not child.is_file():
                            continue
                        rel = child.relative_to(p).as_posix()
                        arc_name = normalize_portable_path(f"{category}/{p.name}/{rel}")
                        raw = child.read_bytes()
                        entries.append((arc_name, raw))
                        checksums[arc_name] = _sha256_bytes(raw)

    manifest = {
        "schema_version": 1,
        "app_version": app_version,
        "created_at": _utc_now().isoformat(),
        "label": safe_label,
        "files": checksums,
        "metadata": dict(metadata) if metadata else {},
    }

    with zipfile.ZipFile(archive_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc_name, raw in entries:
            zf.writestr(arc_name, raw)
        zf.writestr(_MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))

    return archive_path


def verify_backup(archive_path: str | Path) -> BackupVerificationResult:
    """Validate archive structure, safe paths, and SHA-256 checksums."""
    path = Path(archive_path)
    if not path.exists():
        return BackupVerificationResult(
            valid=False,
            archive_path=str(path),
            app_version="",
            file_count=0,
            errors=(f"Backup archive not found: {path}",),
        )

    errors: list[str] = []
    app_version = ""
    file_count = 0

    try:
        with zipfile.ZipFile(path, mode="r") as zf:
            names = set(zf.namelist())
            for name in names:
                try:
                    normalize_portable_path(name)
                except BackupVerificationError as exc:
                    errors.append(str(exc))

            if _MANIFEST_NAME not in names:
                errors.append("Missing manifest.json in backup archive.")
                return BackupVerificationResult(
                    valid=False,
                    archive_path=str(path),
                    app_version="",
                    file_count=0,
                    errors=tuple(errors),
                )

            manifest = json.loads(zf.read(_MANIFEST_NAME).decode("utf-8"))
            app_version = str(manifest.get("app_version", ""))
            expected_files = manifest.get("files")
            if not isinstance(expected_files, dict):
                errors.append("Invalid 'files' mapping in manifest.json.")
                return BackupVerificationResult(
                    valid=False,
                    archive_path=str(path),
                    app_version=app_version,
                    file_count=0,
                    errors=tuple(errors),
                )

            file_count = len(expected_files)
            for rel_name, expected_hash in expected_files.items():
                try:
                    safe_name = normalize_portable_path(str(rel_name))
                except BackupVerificationError as exc:
                    errors.append(str(exc))
                    continue
                if safe_name not in names:
                    errors.append(f"Missing file in archive: {safe_name}")
                    continue
                actual_hash = _sha256_bytes(zf.read(safe_name))
                if actual_hash != str(expected_hash):
                    errors.append(f"Checksum mismatch for '{safe_name}'.")
    except Exception as exc:
        errors.append(f"Failed to read archive: {exc}")

    return BackupVerificationResult(
        valid=len(errors) == 0,
        archive_path=str(path),
        app_version=app_version,
        file_count=file_count,
        errors=tuple(errors),
    )


def restore_backup(
    archive_path: str | Path,
    target_dir: str | Path,
    *,
    overwrite: bool = False,
) -> list[Path]:
    """Verify and safely extract a backup archive into target_dir."""
    verification = verify_backup(archive_path)
    if not verification.valid:
        raise BackupVerificationError(
            f"Backup verification failed: {'; '.join(verification.errors)}"
        )

    dest = Path(target_dir)
    dest.mkdir(parents=True, exist_ok=True)
    restored: list[Path] = []

    with zipfile.ZipFile(archive_path, mode="r") as zf:
        manifest = json.loads(zf.read(_MANIFEST_NAME).decode("utf-8"))
        for rel_name in sorted(manifest["files"].keys()):
            safe_rel = normalize_portable_path(rel_name)
            out_path = (dest / safe_rel).resolve()
            if not str(out_path).startswith(str(dest.resolve())):
                raise BackupVerificationError(f"Path escape blocked: {safe_rel}")
            if out_path.exists() and not overwrite:
                raise OperationsError(f"Refusing to overwrite existing file: {out_path}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(zf.read(safe_rel))
            restored.append(out_path)

    return restored


def prune_backups(backup_dir: str | Path, *, keep_last: int = 5) -> list[Path]:
    """Delete oldest zip backups beyond keep_last and return removed paths."""
    if keep_last < 0:
        raise ValueError("keep_last must be >= 0")
    directory = Path(backup_dir)
    if not directory.exists():
        return []
    archives = sorted(
        directory.glob("*.zip"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    to_remove = archives[keep_last:]
    removed: list[Path] = []
    for path in to_remove:
        path.unlink(missing_ok=True)
        removed.append(path)
    return removed


# ---------------------------------------------------------------------------
# p13-migration: Versioned config/data migrations & JSON export
# ---------------------------------------------------------------------------


MigrationFn = Callable[[dict[str, Any]], dict[str, Any]]


class ConfigMigrator:
    """Applies sequential versioned migrations to configuration documents."""

    def __init__(self) -> None:
        self._steps: dict[int, tuple[int, MigrationFn]] = {}

    def register(self, from_version: int, to_version: int, fn: MigrationFn) -> None:
        if to_version <= from_version:
            raise ValueError("to_version must be > from_version")
        self._steps[from_version] = (to_version, fn)

    def migrate(self, document: Mapping[str, Any], *, target_version: int) -> dict[str, Any]:
        current = dict(document)
        version = int(current.get("schema_version", 1))
        if version > target_version:
            raise MigrationError(
                f"Cannot downgrade schema_version {version} to {target_version}."
            )
        while version < target_version:
            step = self._steps.get(version)
            if step is None:
                raise MigrationError(
                    f"No migration step registered from schema_version {version}."
                )
            next_version, fn = step
            current = dict(fn(current))
            current["schema_version"] = next_version
            version = next_version
        return current


def export_sqlite_tables_json(db_path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """Export all user tables from a SQLite database into JSON-serializable dicts."""
    path = Path(db_path)
    if not path.exists():
        raise OperationsError(f"Database file not found: {path}")
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        tables = [
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        exported: dict[str, list[dict[str, Any]]] = {}
        for table in tables:
            quoted = table.replace('"', '""')
            rows = conn.execute(f'SELECT * FROM "{quoted}"').fetchall()
            exported[table] = [dict(r) for r in rows]
        return exported
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# p13-upgrade: Safe upgrade with automatic rollback
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UpgradeResult:
    """Result of executing a guarded upgrade with pre-upgrade snapshot."""

    succeeded: bool
    rolled_back: bool
    backup_path: str
    error: str | None = None


class SafeUpgradeManager:
    """Snapshots state before upgrading and rolls back automatically on failure."""

    def __init__(self, backup_dir: str | Path) -> None:
        self._backup_dir = Path(backup_dir)

    def run_upgrade(
        self,
        *,
        db_path: str | Path | None = None,
        target_dir: str | Path,
        config_paths: Sequence[str | Path] = (),
        data_paths: Sequence[str | Path] = (),
        from_version: str = "0.1.0",
        upgrade_fn: Callable[[], None],
        health_check_fn: Callable[[], bool] | None = None,
    ) -> UpgradeResult:
        backup_path = create_backup(
            self._backup_dir,
            db_path=db_path,
            config_paths=config_paths,
            data_paths=data_paths,
            app_version=from_version,
            label=f"pre-upgrade-{from_version}",
        )
        try:
            upgrade_fn()
            if health_check_fn is not None and not health_check_fn():
                raise OperationsError("Post-upgrade health check returned False.")
            return UpgradeResult(
                succeeded=True,
                rolled_back=False,
                backup_path=str(backup_path),
            )
        except Exception as exc:
            restore_backup(backup_path, target_dir, overwrite=True)
            return UpgradeResult(
                succeeded=False,
                rolled_back=True,
                backup_path=str(backup_path),
                error=str(exc),
            )


# ---------------------------------------------------------------------------
# p13-scale: Worker capacity & load benchmark helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScaleBenchmarkResult:
    """Summary metrics from a concurrent worker capacity benchmark."""

    total_items: int
    succeeded: int
    failed: int
    concurrency: int
    duration_ms: float
    throughput_per_sec: float
    p50_ms: float
    p95_ms: float
    max_ms: float
    errors: tuple[str, ...] = field(default_factory=tuple)


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, int(round((pct / 100.0) * (len(sorted_values) - 1)))))
    return round(float(sorted_values[idx]), 3)


def run_capacity_benchmark(
    worker_fn: Callable[[int], Any],
    *,
    items: int = 100,
    concurrency: int = 4,
) -> ScaleBenchmarkResult:
    """Run a concurrent load test and report throughput and tail-latency metrics."""
    if items < 1:
        raise ValueError("items must be >= 1")
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")

    latencies: list[float] = []
    errors: list[str] = []
    succeeded = 0
    failed = 0

    def _run_one(idx: int) -> tuple[bool, float, str | None]:
        t0 = time.perf_counter()
        try:
            worker_fn(idx)
            return True, (time.perf_counter() - t0) * 1000.0, None
        except Exception as exc:
            return False, (time.perf_counter() - t0) * 1000.0, str(exc)

    wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_run_one, i) for i in range(items)]
        for fut in as_completed(futures):
            ok, ms, err = fut.result()
            latencies.append(ms)
            if ok:
                succeeded += 1
            else:
                failed += 1
                if err is not None and len(errors) < 10:
                    errors.append(err)

    duration_ms = round((time.perf_counter() - wall_start) * 1000.0, 3)
    latencies.sort()
    throughput = round(items / (duration_ms / 1000.0), 2) if duration_ms > 0 else 0.0
    return ScaleBenchmarkResult(
        total_items=items,
        succeeded=succeeded,
        failed=failed,
        concurrency=concurrency,
        duration_ms=duration_ms,
        throughput_per_sec=throughput,
        p50_ms=_percentile(latencies, 50),
        p95_ms=_percentile(latencies, 95),
        max_ms=round(float(latencies[-1]), 3) if latencies else 0.0,
        errors=tuple(errors),
    )
