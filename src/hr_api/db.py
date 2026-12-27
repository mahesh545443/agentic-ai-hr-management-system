"""Database connection. SQLite here; PostgreSQL in production needs only a new URL."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from common.settings import get_settings
from hr_api.models import Base

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(
            f"sqlite:///{get_settings().hr_db_path.as_posix()}",
            connect_args={"check_same_thread": False, "timeout": 10},
        )

        @event.listens_for(_engine, "connect")
        def on_connect(connection, _record):
            connection.isolation_level = None  # let us send BEGIN ourselves
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")

        @event.listens_for(_engine, "begin")
        def on_begin(connection):
            # IMMEDIATE takes the write lock first, so two leave requests can never
            # both read the same balance and both spend it.
            connection.exec_driver_sql("BEGIN IMMEDIATE")

        Base.metadata.create_all(_engine)
    return _engine


def reset_engine() -> None:
    """Forget the connection. Tests use this to switch to a fresh database file."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def get_session() -> Iterator[Session]:
    with sessionmaker(get_engine())() as session, session.begin():
        yield session
