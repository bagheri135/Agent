"""Tests for Phase 13 backup, restore, portability, migration, upgrade rollback, and scale."""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

import pytest

from agent.operations import (
    BackupVerificationError,
    ConfigMigrator,
    MigrationError,
    SafeUpgradeManager,
    create_backup,
    export_sqlite_tables_json,
    normalize_portable_path,
    prune_backups,
    restore_backup,
    run_capacity_benchmark,
    verify_backup,
)


def _create_sample_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        conn.execute("INSERT INTO items (name) VALUES ('alpha'), ('beta')")
        conn.commit()
    finally:
        conn.close()


def test_backup_verify_restore_and_prune(tmp_path: Path) -> None:
    db_file = tmp_path / "app.db"
    cfg_file = tmp_path / "settings.json"
    data_dir = tmp_path / "runtime"
    data_dir.mkdir()
    _create_sample_db(db_file)
    cfg_file.write_text('{"mode": "local"}', encoding="utf-8")
    (data_dir / "note.txt").write_text("hello", encoding="utf-8")

    backup_dir = tmp_path / "backups"
    archive = create_backup(
        backup_dir,
        db_path=db_file,
        config_paths=[cfg_file],
        data_paths=[data_dir],
        app_version="0.9.0",
    )
    assert archive.exists()

    verification = verify_backup(archive)
    assert verification.valid is True
    assert verification.app_version == "0.9.0"
    assert verification.file_count == 3

    restore_dir = tmp_path / "restored"
    restored_files = restore_backup(archive, restore_dir)
    assert len(restored_files) == 3
    assert (restore_dir / "configs" / "settings.json").read_text(encoding="utf-8") == (
        '{"mode": "local"}'
    )
    assert export_sqlite_tables_json(restore_dir / "db" / "database.sqlite")["items"] == [
        {"id": 1, "name": "alpha"},
        {"id": 2, "name": "beta"},
    ]

    # Tampered archive fails verification and blocks restore
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(archive, "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
        for name in zin.namelist():
            data = zin.read(name)
            if name == "configs/settings.json":
                data = b'{"mode": "CORRUPTED"}'
            zout.writestr(name, data)
    assert verify_backup(tampered).valid is False
    with pytest.raises(BackupVerificationError):
        restore_backup(tampered, tmp_path / "bad_restore")

    # Retention pruning
    create_backup(backup_dir, config_paths=[cfg_file], label="b2")
    create_backup(backup_dir, config_paths=[cfg_file], label="b3")
    removed = prune_backups(backup_dir, keep_last=1)
    assert len(removed) == 2


def test_portable_path_normalization_cross_platform() -> None:
    assert normalize_portable_path(r"C:\Projects\Agent\configs\app.json") == (
        "Projects/Agent/configs/app.json"
    )
    assert normalize_portable_path("/mnt/c/Projects/Agent/db/app.db") == (
        "Projects/Agent/db/app.db"
    )
    assert normalize_portable_path("./data/items.json") == "data/items.json"
    with pytest.raises(BackupVerificationError):
        normalize_portable_path("../../etc/passwd")


def test_config_migrator_sequential_and_guardrails() -> None:
    migrator = ConfigMigrator()
    migrator.register(1, 2, lambda d: {**d, "workers": d.get("concurrency", 2)})
    migrator.register(2, 3, lambda d: {**d, "observability": True})

    out = migrator.migrate({"schema_version": 1, "concurrency": 4}, target_version=3)
    assert out["schema_version"] == 3
    assert out["workers"] == 4
    assert out["observability"] is True

    with pytest.raises(MigrationError):
        migrator.migrate({"schema_version": 3}, target_version=2)
    with pytest.raises(MigrationError):
        migrator.migrate({"schema_version": 1}, target_version=5)


def test_safe_upgrade_rolls_back_on_failure(tmp_path: Path) -> None:
    target = tmp_path / "target"
    cfg_dir = target / "configs"
    cfg_dir.mkdir(parents=True)
    cfg = cfg_dir / "app.json"
    cfg.write_text('{"version": 1}', encoding="utf-8")

    mgr = SafeUpgradeManager(tmp_path / "upgrade_backups")

    def _bad_upgrade() -> None:
        cfg.write_text('{"version": 2, "broken": true}', encoding="utf-8")
        raise RuntimeError("migration exploded")

    result = mgr.run_upgrade(
        target_dir=target,
        config_paths=[cfg],
        from_version="1.0.0",
        upgrade_fn=_bad_upgrade,
    )
    assert result.succeeded is False
    assert result.rolled_back is True
    assert cfg.read_text(encoding="utf-8") == '{"version": 1}'

    ok_result = mgr.run_upgrade(
        target_dir=target,
        config_paths=[cfg],
        from_version="1.0.0",
        upgrade_fn=lambda: cfg.write_text('{"version": 2}', encoding="utf-8"),
        health_check_fn=lambda: True,
    )
    assert ok_result.succeeded is True
    assert ok_result.rolled_back is False
    assert cfg.read_text(encoding="utf-8") == '{"version": 2}'


def test_capacity_benchmark_metrics() -> None:
    def _work(i: int) -> int:
        if i == 5:
            raise ValueError("simulated error")
        return i * 2

    res = run_capacity_benchmark(_work, items=20, concurrency=4)
    assert res.total_items == 20
    assert res.succeeded == 19
    assert res.failed == 1
    assert res.throughput_per_sec > 0
    assert res.max_ms >= res.p95_ms >= res.p50_ms >= 0
