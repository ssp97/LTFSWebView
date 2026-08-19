"""SQLAlchemy engine and initialization helpers."""

from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..config import AppConfig
from .models import Base


def sqlite_url(path: Path) -> str:
    return "sqlite:///" + str(path.resolve()).replace("\\", "/")


def create_engine_for_config(config: AppConfig) -> Engine:
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        sqlite_url(config.database_path),
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    return engine


def initialize_database(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    # create_all does not add columns to tables that already exist.
    with engine.begin() as connection:
        existing_tape_columns = {
            row[1] for row in connection.execute(text("PRAGMA table_info(tapes)"))
        }
        if "name" not in existing_tape_columns:
            connection.execute(text("ALTER TABLE tapes ADD COLUMN name VARCHAR(255)"))
        if "notes" not in existing_tape_columns:
            connection.execute(text("ALTER TABLE tapes ADD COLUMN notes TEXT"))
        if "lto_generation_manual" not in existing_tape_columns:
            connection.execute(
                text("ALTER TABLE tapes ADD COLUMN lto_generation_manual BOOLEAN NOT NULL DEFAULT 0")
            )
    # create_all does not add indexes to tables that already exist.
    with engine.begin() as connection:
        for table in Base.metadata.tables.values():
            for index in table.indexes:
                index.create(connection, checkfirst=True)


def database_is_usable(engine: Engine) -> bool:
    with engine.connect() as connection:
        return connection.execute(text("SELECT 1")).scalar() == 1


def session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
