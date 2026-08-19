"""SQLite schema for tape snapshots and ingestion bookkeeping."""

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import declarative_base


Base = declarative_base()


def utc_now() -> datetime:
    return datetime.utcnow()


class Tape(Base):
    __tablename__ = "tapes"

    id = Column(Integer, primary_key=True)
    identity_key = Column(String(255), nullable=False, unique=True)
    barcode = Column(String(255), nullable=True, index=True)
    volume_uuid = Column(String(255), nullable=True, index=True)
    label = Column(String(255), nullable=True)
    name = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    generation = Column(Integer, nullable=True)
    capacity_bytes = Column(Integer, nullable=True)
    used_bytes = Column(Integer, nullable=True)
    free_bytes = Column(Integer, nullable=True)
    capacity_source = Column(String(64), nullable=True)
    lto_generation = Column(Integer, nullable=True)
    lto_generation_manual = Column(Boolean, nullable=False, default=False)
    status = Column(String(32), nullable=False, default="active")
    file_count = Column(Integer, nullable=False, default=0)
    directory_count = Column(Integer, nullable=False, default=0)
    active_snapshot_id = Column(Integer, ForeignKey("tape_snapshots.id"), nullable=True)
    last_seen_at = Column(DateTime, nullable=True)
    last_indexed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)


class TapeSnapshot(Base):
    __tablename__ = "tape_snapshots"

    id = Column(Integer, primary_key=True)
    tape_id = Column(Integer, ForeignKey("tapes.id"), nullable=False, index=True)
    source_file = Column(Text, nullable=False)
    source_size = Column(Integer, nullable=False)
    source_mtime = Column(Integer, nullable=False)
    volume_uuid = Column(String(255), nullable=True)
    generation = Column(Integer, nullable=True)
    update_time = Column(DateTime, nullable=True)
    partition = Column(String(8), nullable=True)
    start_block = Column(Integer, nullable=True)
    mode = Column(String(32), nullable=False, default="snapshot")
    status = Column(String(32), nullable=False, default="valid")
    file_count = Column(Integer, nullable=False, default=0)
    directory_count = Column(Integer, nullable=False, default=0)
    parsed_at = Column(DateTime, nullable=False, default=utc_now)
    created_at = Column(DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        Index("ix_tape_snapshots_order", "tape_id", "generation", "update_time", "source_mtime"),
        Index("ix_tape_snapshots_source_file", "source_file"),
    )


class FileRecord(Base):
    __tablename__ = "files"

    id = Column(Integer, primary_key=True)
    tape_id = Column(Integer, ForeignKey("tapes.id"), nullable=False)
    snapshot_id = Column(Integer, ForeignKey("tape_snapshots.id"), nullable=False)
    path = Column(Text, nullable=False)
    parent_path = Column(Text, nullable=False, default="")
    name = Column(Text, nullable=False)
    extension = Column(String(32), nullable=True)
    size_bytes = Column(Integer, nullable=True)
    created_at_source = Column(DateTime, nullable=True)
    modified_at = Column(DateTime, nullable=True)
    accessed_at = Column(DateTime, nullable=True)
    checksum = Column(String(128), nullable=True)
    file_uid = Column(Integer, nullable=True)
    is_directory = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        UniqueConstraint("tape_id", "path", name="uq_files_tape_path"),
        Index("ix_files_tape_parent", "tape_id", "parent_path"),
        Index("ix_files_tape_browse", "tape_id", "parent_path", "is_directory", "name", "id"),
        Index("ix_files_tape_name", "tape_id", "name"),
        Index("ix_files_tape_path", "tape_id", "path"),
        Index("ix_files_tape_extension", "tape_id", "extension"),
        Index("ix_files_tape_modified", "tape_id", "modified_at"),
        Index("ix_files_tape_size", "tape_id", "size_bytes"),
        Index(
            "ix_files_recent_file",
            "modified_at",
            "id",
            sqlite_where=text("is_directory = 0"),
        ),
    )


class SchemaSource(Base):
    __tablename__ = "schema_sources"

    id = Column(Integer, primary_key=True)
    source_file = Column(Text, nullable=False, unique=True)
    file_size = Column(Integer, nullable=False)
    file_mtime = Column(Integer, nullable=False)
    fingerprint = Column(String(512), nullable=False)
    last_seen_at = Column(DateTime, nullable=True)
    last_processed_at = Column(DateTime, nullable=True)
    last_status = Column(String(32), nullable=True)
    last_error = Column(Text, nullable=True)


class MediaReport(Base):
    __tablename__ = "media_reports"

    id = Column(Integer, primary_key=True)
    tape_id = Column(Integer, ForeignKey("tapes.id"), nullable=False, index=True)
    source_file = Column(Text, nullable=False)
    barcode = Column(String(255), nullable=True)
    format = Column(String(128), nullable=True)
    serial_number = Column(String(128), nullable=True)
    capacity_bytes = Column(Integer, nullable=True)
    used_bytes = Column(Integer, nullable=True)
    free_bytes = Column(Integer, nullable=True)
    capacity_loss_bytes = Column(Integer, nullable=True)
    load_count = Column(Integer, nullable=True)
    total_read_bytes = Column(Integer, nullable=True)
    total_write_bytes = Column(Integer, nullable=True)
    partition_details_json = Column(Text, nullable=True)
    parsed_at = Column(DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        Index("ix_media_reports_latest", "tape_id", "parsed_at", "id"),
    )


class IngestEvent(Base):
    __tablename__ = "ingest_events"

    id = Column(Integer, primary_key=True)
    source_file = Column(Text, nullable=False)
    event_type = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    started_at = Column(DateTime, nullable=False, default=utc_now)
    finished_at = Column(DateTime, nullable=True)
    items_added = Column(Integer, nullable=False, default=0)
    items_updated = Column(Integer, nullable=False, default=0)
    items_deleted = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)

    __table_args__ = (
        Index("ix_ingest_events_recent", "started_at", "id"),
    )


class AppSetting(Base):
    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True)
    key = Column(String(128), nullable=False, unique=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)
