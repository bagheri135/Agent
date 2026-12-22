from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agent.db.session import Database


def test_engine_and_session_factory_are_configured() -> None:
    database = Database("sqlite:///:memory:")

    assert database.engine.url.database == ":memory:"
    session = database.session_factory()
    assert isinstance(session, Session)
    session.close()

    database.dispose()


def test_session_scope_commits_successful_work() -> None:
    database = Database("sqlite:///:memory:")

    with database.session_scope() as session:
        session.execute(text("CREATE TABLE records (value INTEGER)"))
        session.execute(text("INSERT INTO records (value) VALUES (7)"))

    with database.session_scope() as session:
        assert session.scalar(text("SELECT value FROM records")) == 7

    database.dispose()


def test_session_scope_rolls_back_and_reraises_exception() -> None:
    database = Database("sqlite:///:memory:")

    with database.engine.begin() as connection:
        connection.execute(text("CREATE TABLE records (value INTEGER)"))

    try:
        with database.session_scope() as session:
            session.execute(text("INSERT INTO records (value) VALUES (9)"))
            raise RuntimeError("force rollback")
    except RuntimeError as error:
        assert str(error) == "force rollback"
    else:
        raise AssertionError("session_scope must re-raise caller exceptions")

    with database.session_scope() as session:
        assert session.scalar(text("SELECT count(*) FROM records")) == 0

    database.dispose()


def test_session_scope_closes_session_after_success_and_failure() -> None:
    database = Database("sqlite:///:memory:")
    captured: list[Session] = []

    try:
        with database.session_scope() as session:
            captured.append(session)
            session.execute(text("SELECT 1"))
            raise ValueError("close check")
    except ValueError:
        pass

    assert captured[0].in_transaction() is False
    assert len(captured[0].identity_map) == 0

    database.dispose()


def test_database_dispose_releases_engine_resources() -> None:
    database = Database("sqlite:///:memory:")
    connection = database.engine.connect()
    connection.close()
    original_pool = database.engine.pool

    database.dispose()

    assert database.engine.pool is not original_pool


def test_sqlite_connections_enforce_foreign_keys() -> None:
    database = Database("sqlite:///:memory:")
    try:
        with database.engine.begin() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            connection.exec_driver_sql("CREATE TABLE parents (id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql(
                "CREATE TABLE children (parent_id INTEGER REFERENCES parents(id))"
            )
            try:
                connection.exec_driver_sql("INSERT INTO children (parent_id) VALUES (99)")
            except IntegrityError:
                pass
            else:
                raise AssertionError("SQLite must reject dangling foreign keys")
    finally:
        database.dispose()
