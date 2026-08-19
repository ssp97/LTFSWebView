"""Database operations for removing catalog entries."""

from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.engine import Engine

from ..db.models import FileRecord, MediaReport, SchemaSource, Tape, TapeSnapshot
from ..db.session import session_factory


def delete_tape(engine: Engine, tape_id: int) -> Optional[dict]:
    """Remove a tape and all records owned by its indexed snapshots."""

    session = session_factory(engine)()
    try:
        with session.begin():
            tape = session.get(Tape, tape_id)
            if tape is None:
                return None

            source_files = set(
                session.scalars(
                    select(TapeSnapshot.source_file).where(TapeSnapshot.tape_id == tape_id)
                ).all()
            )

            # Clear the circular active-snapshot reference before deleting snapshots.
            session.execute(
                update(Tape)
                .where(Tape.id == tape_id)
                .values(active_snapshot_id=None)
            )
            files_deleted = session.execute(
                delete(FileRecord).where(FileRecord.tape_id == tape_id)
            ).rowcount or 0
            reports_deleted = session.execute(
                delete(MediaReport).where(MediaReport.tape_id == tape_id)
            ).rowcount or 0
            snapshots_deleted = session.execute(
                delete(TapeSnapshot).where(TapeSnapshot.tape_id == tape_id)
            ).rowcount or 0
            session.execute(delete(Tape).where(Tape.id == tape_id))

            sources_deleted = 0
            for source_file in source_files:
                still_used = session.scalar(
                    select(TapeSnapshot.id)
                    .where(TapeSnapshot.source_file == source_file)
                    .limit(1)
                )
                if still_used is None:
                    sources_deleted += session.execute(
                        delete(SchemaSource).where(SchemaSource.source_file == source_file)
                    ).rowcount or 0

            return {
                "status": "deleted",
                "tape_id": tape_id,
                "files_deleted": files_deleted,
                "reports_deleted": reports_deleted,
                "snapshots_deleted": snapshots_deleted,
                "sources_deleted": sources_deleted,
            }
    finally:
        session.close()
