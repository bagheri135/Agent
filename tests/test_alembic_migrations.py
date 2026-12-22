import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config


ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = ROOT / "alembic.ini"
BASELINE_REVISION = "0001_initial_schema_baseline"


def make_config(database_path: Path) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = f"sqlite:///{database_path.as_posix()}"
    return config


def test_alembic_config_points_to_versioned_migration_directory() -> None:
    config = Config(str(ALEMBIC_INI))

    assert config.get_main_option("script_location") == "src/agent/db/migrations"
    versions = ROOT / "src" / "agent" / "db" / "migrations" / "versions"
    assert versions.is_dir()
    assert (versions / "0001_initial_schema_baseline.py").is_file()


def test_upgrade_head_records_baseline_revision(tmp_path: Path) -> None:
    database_path = tmp_path / "upgrade.db"
    command.upgrade(make_config(database_path), "head")

    with sqlite3.connect(database_path) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert version == (BASELINE_REVISION,)
    assert tables == {"alembic_version"}  # Migration tracking only; no domain schema.


def test_downgrade_base_clears_migration_version_rows(tmp_path: Path) -> None:
    database_path = tmp_path / "downgrade.db"
    config = make_config(database_path)
    command.upgrade(config, "head")
    command.downgrade(config, "base")

    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        version_rows = connection.execute("SELECT version_num FROM alembic_version").fetchall()

    # Alembic retains its internal version table at base, but removes the revision row.
    assert "alembic_version" in tables
    assert version_rows == []


def test_upgrade_and_downgrade_are_repeatable_for_fresh_databases(tmp_path: Path) -> None:
    database_path = tmp_path / "cycle.db"
    config = make_config(database_path)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            BASELINE_REVISION,
        )


def test_baseline_revision_is_a_valid_root_revision_with_no_domain_schema() -> None:
    from importlib.util import module_from_spec, spec_from_file_location

    revision_path = (
        ROOT
        / "src"
        / "agent"
        / "db"
        / "migrations"
        / "versions"
        / "0001_initial_schema_baseline.py"
    )
    spec = spec_from_file_location("agent_initial_migration", revision_path)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.revision == BASELINE_REVISION
    assert module.down_revision is None
    assert callable(module.upgrade)
    assert callable(module.downgrade)
