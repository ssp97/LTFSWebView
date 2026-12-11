"""Transactional, disk-backed import of complete LTFS snapshots."""

import json
import logging
import os
import sqlite3
import tempfile
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ..config import AppConfig
from ..db.models import FileRecord, IngestEvent, MediaReport, SchemaSource, Tape, TapeSnapshot
from ..db.session import session_factory
from ..parsers.cm_parser import infer_lto_generation, parse_cm
from ..parsers.ltfs_xml_parser import SchemaParseError, parse_schema
from ..parsers.models import MediaReport as ParsedMediaReport


logger = logging.getLogger(__name__)
_DB_IMPORT_LOCK = threading.Lock()


@dataclass(frozen=True)
class ImportResult:
    status: str
    source_file: str
    tape_id: Optional[int] = None
    snapshot_id: Optional[int] = None
    file_count: int = 0
    directory_count: int = 0
    error_message: Optional[str] = None


def _now() -> datetime:
    return datetime.utcnow()


def _duration_ms(started: datetime) -> int:
    return max(0, int((_now() - started).total_seconds() * 1000))


def _fingerprint(source: Path, stat_result: os.stat_result) -> str:
    return "%s:%d:%d" % (source.resolve(), stat_result.st_size, stat_result.st_mtime_ns)


def _time_key(value: Optional[datetime]) -> float:
    if value is None:
        return float("-inf")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _snapshot_key(generation: Optional[int], update_time: Optional[datetime], source_mtime: int):
    return (
        generation if generation is not None else -1,
        _time_key(update_time),
        source_mtime,
    )


def _ensure_source_record(
    session: Session,
    source: Path,
    stat_result: os.stat_result,
    status: str,
    error_message: Optional[str],
    processed: bool,
) -> None:
    source_name = str(source.resolve())
    record = session.execute(
        select(SchemaSource).where(SchemaSource.source_file == source_name)
    ).scalar_one_or_none()
    now = _now()
    if record is None:
        record = SchemaSource(
            source_file=source_name,
            file_size=stat_result.st_size,
            file_mtime=stat_result.st_mtime_ns,
            fingerprint=_fingerprint(source, stat_result),
        )
        session.add(record)
    record.file_size = stat_result.st_size
    record.file_mtime = stat_result.st_mtime_ns
    record.fingerprint = _fingerprint(source, stat_result)
    record.last_seen_at = now
    if processed:
        record.last_processed_at = now
    record.last_status = status
    record.last_error = error_message


def _record_event(
    session: Session,
    source: Path,
    event_type: str,
    status: str,
    started: datetime,
    error_message: Optional[str] = None,
    items_added: int = 0,
    items_updated: int = 0,
    items_deleted: int = 0,
) -> IngestEvent:
    event = IngestEvent(
        source_file=str(source.resolve()),
        event_type=event_type,
        status=status,
        started_at=started,
        finished_at=_now(),
        items_added=items_added,
        items_updated=items_updated,
        items_deleted=items_deleted,
        error_message=error_message,
        duration_ms=_duration_ms(started),
    )
    session.add(event)
    return event


def _record_failure(
    engine: Engine,
    source: Path,
    started: datetime,
    error_message: str,
    stat_result: Optional[os.stat_result],
) -> ImportResult:
    session = session_factory(engine)()
    try:
        with session.begin():
            if stat_result is not None:
                _ensure_source_record(session, source, stat_result, "failed", error_message, False)
            _record_event(session, source, "import", "failed", started, error_message)
        logger.error("schema import failed for %s: %s", source, error_message)
    finally:
        session.close()
    return ImportResult("failed", str(source.resolve()), error_message=error_message)


def _create_staging_database(database_directory: Path):
    database_directory.mkdir(parents=True, exist_ok=True)
    file_descriptor, file_name = tempfile.mkstemp(
        prefix="ltfs-staging-", suffix=".db", dir=str(database_directory)
    )
    os.close(file_descriptor)
    connection = sqlite3.connect(file_name)
    connection.execute("PRAGMA journal_mode=OFF")
    connection.execute("PRAGMA synchronous=OFF")
    connection.execute(
        """
        CREATE TABLE staged_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL,
            parent_path TEXT NOT NULL,
            name TEXT NOT NULL,
            extension TEXT,
            size_bytes INTEGER,
            created_at_source TEXT,
            modified_at TEXT,
            accessed_at TEXT,
            checksum TEXT,
            is_directory INTEGER NOT NULL,
            file_uid INTEGER
        )
        """
    )
    connection.commit()
    return Path(file_name), connection


def _stage_batch(connection: sqlite3.Connection, batch) -> None:
    def serialized_time(value) -> Optional[str]:
        if value is None:
            return None
        return value if isinstance(value, str) else value.isoformat()

    connection.executemany(
        """
        INSERT INTO staged_files (
            path, parent_path, name, extension, size_bytes,
            created_at_source, modified_at, accessed_at, checksum,
            is_directory, file_uid
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                item.path,
                item.parent_path,
                item.name,
                item.extension,
                item.size_bytes,
                serialized_time(item.created_at),
                serialized_time(item.modified_at),
                serialized_time(item.accessed_at),
                item.checksum,
                1 if item.is_directory else 0,
                item.file_uid,
            )
            for item in batch
        ],
    )


def _parse_datetime(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def _identity_key(barcode: Optional[str], volume_uuid: Optional[str]) -> str:
    if volume_uuid:
        return "uuid:%s" % volume_uuid
    if barcode:
        return "barcode:%s" % barcode
    raise SchemaParseError("missing tape identity: root barcode or volumeuuid")


def _find_tape(session: Session, barcode: Optional[str], volume_uuid: Optional[str], identity: str) -> Optional[Tape]:
    tape = session.execute(select(Tape).where(Tape.identity_key == identity)).scalar_one_or_none()
    if tape is not None:
        return tape
    if volume_uuid:
        tape = session.execute(select(Tape).where(Tape.volume_uuid == volume_uuid)).scalar_one_or_none()
    if tape is None and barcode:
        tape = session.execute(select(Tape).where(Tape.barcode == barcode)).scalar_one_or_none()
    return tape


def _media_report_values(report: ParsedMediaReport):
    return {
        "capacity_bytes": report.capacity_bytes,
        "used_bytes": report.used_bytes,
        "free_bytes": report.free_bytes,
        "capacity_source": "media_report",
    }


def _attach_staging(connection, staging_path: Path, stage_alias: str) -> None:
    """Attach staging database on the underlying DBAPI connection outside a transaction."""

    raw_conn = connection.connection.driver_connection
    raw_conn.execute(f'ATTACH DATABASE ? AS "{stage_alias}"', (str(staging_path),))
    if connection.in_transaction():
        connection.commit()


def _detach_staging(connection, stage_alias: str) -> None:
    """Detach staging database from the same connection, invalidating it if detach fails."""

    try:
        if connection.in_transaction():
            connection.rollback()
        raw_conn = connection.connection.driver_connection
        if raw_conn.in_transaction:
            raw_conn.rollback()
        raw_conn.execute(f'DETACH DATABASE "{stage_alias}"')
        if connection.in_transaction():
            connection.commit()
    except Exception as exc:
        logger.warning("failed to detach staging database %s: %s", stage_alias, exc)
        connection.invalidate()


def _insert_staged_files(
    session: Session,
    stage_alias: str,
    tape_id: int,
    snapshot_id: int,
) -> int:
    """Copy staged rows inside SQLite instead of materializing them in Python."""

    connection = session.connection()
    insert_result = connection.exec_driver_sql(
        f"""
        INSERT INTO files (
            tape_id, snapshot_id, path, parent_path, name, extension,
            size_bytes, created_at_source, modified_at, accessed_at,
            checksum, file_uid, is_directory, created_at, updated_at
        )
        SELECT ?, ?, path, parent_path, name, extension,
               size_bytes, created_at_source, modified_at, accessed_at,
               checksum, file_uid, is_directory,
               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM "{stage_alias}".staged_files
        """,
        (tape_id, snapshot_id),
    )
    insert_result.close()
    count_result = connection.exec_driver_sql("SELECT changes()")
    try:
        return int(count_result.scalar_one())
    finally:
        count_result.close()


def _rebuild_tape_search_index_best_effort(engine: Engine, tape_id: int, config: Optional[AppConfig]) -> None:
    """Rebuild the derived FTS segment for one tape without failing the import."""

    try:
        from .search_index import rebuild_tape_search_index

        database_path = Path(config.database_path) if config is not None else Path("data/ltfs.db")
        # Use a direct sqlite3 connection to avoid SQLAlchemy transaction overhead.
        import sqlite3

        connection = sqlite3.connect(str(database_path))
        try:
            connection.execute("PRAGMA busy_timeout=30000")
            rebuild_tape_search_index(connection, tape_id)
        finally:
            connection.close()
    except Exception as exc:  # pragma: no cover - best effort, must not fail import
        logger.warning("search index rebuild failed for tape %s: %s", tape_id, exc)


def import_schema(
    engine: Engine,
    source_path: Path,
    config: Optional[AppConfig] = None,
    cm_path: Optional[Path] = None,
    batch_size: Optional[int] = None,
    force: bool = False,
) -> ImportResult:
    """Import one complete schema snapshot without disturbing old valid data."""

    source = Path(source_path)
    started = _now()
    stat_result: Optional[os.stat_result] = None
    staging_path: Optional[Path] = None
    staging: Optional[sqlite3.Connection] = None
    configured_batch_size = batch_size or (config.batch_size if config else 1000)

    try:
        stat_result = source.stat()
        source_name = str(source.resolve())
        fingerprint = _fingerprint(source, stat_result)
        source_session = session_factory(engine)()
        try:
            with source_session.begin():
                source_record = source_session.scalar(
                    select(SchemaSource).where(SchemaSource.source_file == source_name)
                )
                if (
                    not force
                    and source_record is not None
                    and source_record.fingerprint == fingerprint
                    and source_record.last_status == "imported"
                ):
                    source_record.last_seen_at = _now()
                    _record_event(source_session, source, "import", "duplicate", started)
                    return ImportResult("duplicate", source_name)
        finally:
            source_session.close()
        staging_path, staging = _create_staging_database(
            (config.database_path.parent if config else Path("data"))
        )
        staging.execute("BEGIN")
        try:
            parsed = parse_schema(
                source,
                on_batch=lambda batch: _stage_batch(staging, batch),
                batch_size=configured_batch_size,
                parse_times=False,
            )
            if parsed.file_count == 0 and parsed.directory_count == 0:
                staged_count = staging.execute("SELECT COUNT(*) FROM staged_files").fetchone()[0]
                if staged_count != 0:
                    raise SchemaParseError("staging count mismatch for empty snapshot")
            staged_files, staged_directories, used_bytes = staging.execute(
                "SELECT SUM(CASE WHEN is_directory = 0 THEN 1 ELSE 0 END), "
                "SUM(CASE WHEN is_directory = 1 THEN 1 ELSE 0 END), "
                "COALESCE(SUM(CASE WHEN is_directory = 0 THEN size_bytes ELSE 0 END), 0) "
                "FROM staged_files"
            ).fetchone()
            staged_files = staged_files or 0
            staged_directories = staged_directories or 0
            used_bytes = used_bytes or 0
            if staged_files != parsed.file_count or staged_directories != parsed.directory_count:
                raise SchemaParseError(
                    "staging count mismatch: parsed %d/%d, staged %d/%d"
                    % (parsed.file_count, parsed.directory_count, staged_files, staged_directories)
                )
            staging.commit()
        except Exception:
            staging.rollback()
            raise
        staging.close()
        staging = None
        final_stat_result = source.stat()
        if (
            final_stat_result.st_size != stat_result.st_size
            or final_stat_result.st_mtime_ns != stat_result.st_mtime_ns
        ):
            raise SchemaParseError("source file changed while it was being parsed")

        report: Optional[ParsedMediaReport] = None
        matching_cm = cm_path or source.with_suffix(".cm")
        if matching_cm.exists():
            report = parse_cm(matching_cm)
        detected_lto_generation = (
            report.lto_generation
            if report is not None and report.lto_generation is not None
            else infer_lto_generation(parsed.barcode, source.stem)
        )

        stage_alias = "ltfs_stage_%s" % uuid.uuid4().hex[:12]
        success_tape_id: Optional[int] = None
        success_result: Optional[ImportResult] = None
        with _DB_IMPORT_LOCK:
            with engine.connect() as conn:
                stage_attached = False
                session = Session(bind=conn, expire_on_commit=False)
                try:
                    _attach_staging(conn, staging_path, stage_alias)
                    stage_attached = True
                    with session.begin():
                        identity = _identity_key(parsed.barcode, parsed.volume_uuid)
                        tape = _find_tape(session, parsed.barcode, parsed.volume_uuid, identity)
                        if tape is None:
                            tape = Tape(identity_key=identity, barcode=parsed.barcode, label=parsed.barcode)
                            session.add(tape)
                            session.flush()
                        elif tape.identity_key != identity:
                            tape.identity_key = identity

                        current = session.get(TapeSnapshot, tape.active_snapshot_id) if tape.active_snapshot_id else None
                        candidate_key = _snapshot_key(parsed.generation, parsed.update_time, stat_result.st_mtime_ns)
                        if current is not None:
                            current_key = _snapshot_key(current.generation, current.update_time, current.source_mtime)
                            if candidate_key <= current_key and not force:
                                status = "duplicate" if (
                                    current.source_file == str(source.resolve())
                                    and current.source_size == stat_result.st_size
                                    and current.source_mtime == stat_result.st_mtime_ns
                                ) else "stale"
                                _ensure_source_record(session, source, stat_result, status, None, False)
                                _record_event(session, source, "import", status, started)
                                return ImportResult(status, str(source.resolve()), tape_id=tape.id)

                        snapshot = TapeSnapshot(
                            tape_id=tape.id,
                            source_file=str(source.resolve()),
                            source_size=stat_result.st_size,
                            source_mtime=stat_result.st_mtime_ns,
                            volume_uuid=parsed.volume_uuid,
                            generation=parsed.generation,
                            update_time=parsed.update_time,
                            partition=parsed.partition,
                            start_block=parsed.start_block,
                            mode=parsed.mode,
                            status="valid",
                            file_count=parsed.file_count,
                            directory_count=parsed.directory_count,
                            parsed_at=_now(),
                            created_at=_now(),
                        )
                        session.add(snapshot)
                        session.flush()

                        previous_file_count = tape.file_count or 0
                        session.execute(delete(FileRecord).where(FileRecord.tape_id == tape.id))
                        inserted = _insert_staged_files(
                            session, stage_alias, tape.id, snapshot.id
                        )
                        if inserted != staged_files + staged_directories:
                            raise RuntimeError("staged file insertion count mismatch")

                        tape.barcode = parsed.barcode
                        tape.volume_uuid = parsed.volume_uuid
                        tape.label = parsed.barcode
                        tape.generation = parsed.generation
                        if not tape.lto_generation_manual and detected_lto_generation is not None:
                            tape.lto_generation = detected_lto_generation
                        tape.used_bytes = used_bytes
                        tape.file_count = parsed.file_count
                        tape.directory_count = parsed.directory_count
                        tape.status = "active"
                        tape.active_snapshot_id = snapshot.id
                        tape.last_seen_at = _now()
                        tape.last_indexed_at = _now()
                        if report is not None:
                            session.add(
                                MediaReport(
                                    tape_id=tape.id,
                                    source_file=str(report.source_file.resolve()),
                                    barcode=report.barcode,
                                    format=report.format,
                                    serial_number=report.serial_number,
                                    capacity_bytes=report.capacity_bytes,
                                    used_bytes=report.used_bytes,
                                    free_bytes=report.free_bytes,
                                    capacity_loss_bytes=report.capacity_loss_bytes,
                                    load_count=report.load_count,
                                    total_read_bytes=report.total_read_bytes,
                                    total_write_bytes=report.total_write_bytes,
                                    partition_details_json=json.dumps(
                                        [item.__dict__ for item in report.partitions], ensure_ascii=False
                                    ),
                                    parsed_at=_now(),
                                )
                            )
                            for key, value in _media_report_values(report).items():
                                setattr(tape, key, value)
                        else:
                            # No media report: fall back to LTO capacity estimate if we
                            # know the generation (from barcode / manual), otherwise
                            # keep the legacy file_length_sum marker (no total capacity).
                            try:
                                from .capacity import estimate_tape_capacity
                            except ImportError:
                                estimate_tape_capacity = None  # type: ignore
                            estimated = None
                            if estimate_tape_capacity is not None:
                                # Use the effective tape generation (respects manual flag)
                                estimated = estimate_tape_capacity(tape.lto_generation, used_bytes)
                            if estimated is not None and estimated[0] is not None:
                                cap, free, est_source = estimated
                                tape.capacity_bytes = cap
                                tape.free_bytes = free
                                tape.capacity_source = est_source
                            else:
                                tape.capacity_source = "file_length_sum"
                                tape.capacity_bytes = None
                                tape.free_bytes = None

                        _ensure_source_record(session, source, stat_result, "imported", None, True)
                        _record_event(
                            session,
                            source,
                            "import",
                            "success",
                            started,
                            items_added=parsed.file_count + parsed.directory_count,
                            items_updated=previous_file_count,
                            items_deleted=previous_file_count,
                        )
                        success_result = ImportResult(
                            "success",
                            str(source.resolve()),
                            tape_id=tape.id,
                            snapshot_id=snapshot.id,
                            file_count=parsed.file_count,
                            directory_count=parsed.directory_count,
                        )
                        success_tape_id = tape.id
                finally:
                    session.close()
                    if stage_attached:
                        _detach_staging(conn, stage_alias)
            # Commit has succeeded; rebuild the derived search segment best-effort.
            if success_tape_id is not None and success_result is not None:
                _rebuild_tape_search_index_best_effort(engine, success_tape_id, config)
                return success_result
            # Fallback (should not happen) – still return whatever we have.
            return success_result  # type: ignore[return-value]
    except Exception as exc:
        return _record_failure(engine, source, started, str(exc), stat_result)
    finally:
        if staging is not None:
            staging.close()
        if staging_path is not None:
            try:
                staging_path.unlink()
            except OSError:
                logger.warning("could not remove staging database %s", staging_path)
