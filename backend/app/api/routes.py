"""Catalog, search, settings, and ingestion API routes."""

import logging
import hashlib
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Optional

import psutil
from fastapi import APIRouter, Body, File, HTTPException, Query, Request, UploadFile
from sqlalchemy import func, or_, select, text

from ..db.models import FileRecord, IngestEvent, MediaReport, Tape, TapeSnapshot
from ..services.catalog import delete_tape
from ..services.importer import import_schema
from ..services.settings import load_runtime_config, save_runtime_settings, settings_payload
from ..config import with_runtime_settings


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _page_values(page: int, page_size: int):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    return page, page_size, (page - 1) * page_size


def _tokenize_query(raw: str) -> list[tuple[str, bool]]:
    """Split raw query into tokens, respecting quoted phrases.

    Returns list of (token, is_quoted) where ``is_quoted`` is True when the
    token was enclosed in ``\"`` or ``'`` – used to keep phrase contiguity.
    """

    tokens: list[tuple[str, bool]] = []
    current: list[str] = []
    in_double = False
    in_single = False
    token_quoted = False
    for ch in raw:
        if ch == '"' and not in_single:
            if in_double:
                in_double = False
                token_quoted = True
            else:
                in_double = True
            continue
        if ch == "'" and not in_double:
            if in_single:
                in_single = False
                token_quoted = True
            else:
                in_single = True
            continue
        if ch.isspace() and not in_double and not in_single:
            if current:
                tokens.append(("".join(current), token_quoted))
                current = []
                token_quoted = False
            continue
        current.append(ch)
    if current:
        tokens.append(("".join(current), token_quoted))
    return [(t, q) for t, q in tokens if t]


def _parse_search_query(raw: str) -> tuple[list[str], list[str], list[str]]:
    """Parse Everything-like free-text query.

    Returns ``(terms, path_prefixes, extensions)``.

    * ``terms`` – plain search tokens, quoted phrases stay single.
    * ``path_prefixes`` – values after ``path:``/``parent:``/``infolder:``/``p:``
      or tokens ending with ``/``/``\\`` (Everything ``documents\\`` style).
    * ``extensions`` – values after ``ext:`` split by ``;,|``.
    """

    stripped = raw.strip()
    lowered_stripped = stripped.lower()
    # Pure folder prefix without ``path:`` – e.g. ``资料 2026/`` or ``"资料 2026/"``
    # Everything allows ``documents\\`` style; with spaces the query is quoted.
    if stripped.endswith(("/", "\\")) and not any(
        p in lowered_stripped for p in ("ext:", "path:", "parent:", "infolder:", "p:")
    ):
        val = stripped.rstrip("/\\").strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1].strip()
        # Strip inner quotes that may remain from ``"a b/"`` tokenisation edge
        val = val.strip('"').strip("'").strip()
        if val:
            return [], [val], []

    tokens = _tokenize_query(raw)
    terms: list[str] = []
    path_prefixes: list[str] = []
    extensions: list[str] = []
    for token, _is_quoted in tokens:
        lowered = token.lower()
        if lowered.startswith("ext:"):
            val = token[4:].strip()
            if val:
                for part in re.split(r"[;,|]+", val):
                    part = part.strip()
                    if part:
                        extensions.append(part)
            continue
        if any(lowered.startswith(p) for p in ("path:", "parent:", "infolder:", "p:")):
            _, val = token.split(":", 1)
            val = val.strip()
            if val:
                path_prefixes.append(val)
            continue
        if token.endswith("/") or token.endswith("\\"):
            val = token.rstrip("/\\").strip()
            if val:
                path_prefixes.append(val)
            continue
        terms.append(token)
    return terms, path_prefixes, extensions


def _split_extensions(value: Optional[str]) -> list[str]:
    """Split extension filter by ``;,|``/space, normalise to ``.ext`` lower-case."""

    if not value:
        return []
    parts = re.split(r"[;,|\s]+", value)
    result: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not part.startswith("."):
            part = "." + part
        result.append(part.lower())
    return result


def _normalize_extensions(values: list[str]) -> list[str]:
    """Normalise a list of raw extension strings and deduplicate."""

    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        raw = raw.strip()
        if not raw:
            continue
        if not raw.startswith("."):
            raw = "." + raw
        norm = raw.lower()
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _tape_payload(tape: Tape, report: Optional[MediaReport] = None) -> dict:
    return {
        "id": tape.id,
        "identity_key": tape.identity_key,
        "barcode": tape.barcode,
        "volume_uuid": tape.volume_uuid,
        "label": tape.label,
        "name": tape.name,
        "notes": tape.notes,
        "generation": tape.generation,
        "capacity_bytes": tape.capacity_bytes,
        "used_bytes": tape.used_bytes,
        "free_bytes": tape.free_bytes,
        "capacity_source": tape.capacity_source,
        "lto_generation": tape.lto_generation,
        "status": tape.status,
        "file_count": tape.file_count,
        "directory_count": tape.directory_count,
        "active_snapshot_id": tape.active_snapshot_id,
        "last_seen_at": tape.last_seen_at,
        "last_indexed_at": tape.last_indexed_at,
        "report": {
            "source_file": report.source_file,
            "format": report.format,
            "serial_number": report.serial_number,
            "capacity_loss_bytes": report.capacity_loss_bytes,
            "load_count": report.load_count,
        } if report else None,
    }


def _file_payload(
    item: FileRecord,
    tape_barcode: Optional[str] = None,
    tape_name: Optional[str] = None,
) -> dict:
    return {
        "id": item.id,
        "tape_id": item.tape_id,
        "tape_barcode": tape_barcode,
        "tape_name": tape_name,
        "snapshot_id": item.snapshot_id,
        "path": item.path,
        "parent_path": item.parent_path,
        "name": item.name,
        "extension": item.extension,
        "size_bytes": item.size_bytes,
        "created_at_source": item.created_at_source,
        "modified_at": item.modified_at,
        "accessed_at": item.accessed_at,
        "checksum": item.checksum,
        "file_uid": item.file_uid,
        "is_directory": item.is_directory,
    }


def _process_state() -> str:
    for process in psutil.process_iter(["name", "exe"]):
        try:
            name = (process.info.get("name") or "").lower()
            executable = (process.info.get("exe") or "").lower()
            if name == "ltfscopygui.exe" or executable.endswith("\\ltfscopygui.exe"):
                return "running"
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return "not_running"


@router.get("/status")
def status(request: Request) -> dict:
    config = request.app.state.config
    session = request.app.state.session_factory()
    try:
        tape_count = session.scalar(select(func.count()).select_from(Tape)) or 0
        recorded_pending = session.scalar(
            select(func.count()).select_from(IngestEvent).where(IngestEvent.status == "queued")
        ) or 0
        ingest_state = request.app.state.scan_manager.state()
        pending_count = max(
            recorded_pending,
            ingest_state["discovered"] - ingest_state["processed"]
            if ingest_state["status"] == "running"
            else 0,
        )
        return {
            "database": str(config.database_path),
            "source_path": str(config.source_path),
            "tape_count": tape_count,
            "pending_queue_count": pending_count,
            "ltfscopygui": _process_state(),
            "watcher": {
                "enabled": config.watch_enabled,
                "source_path_exists": config.source_path.is_dir(),
            },
            "ingest": ingest_state,
        }
    finally:
        session.close()


@router.get("/dashboard")
def dashboard(request: Request) -> dict:
    config = request.app.state.config
    session = request.app.state.session_factory()
    try:
        tapes = session.scalars(
            select(Tape).order_by(func.coalesce(Tape.name, Tape.barcode, Tape.volume_uuid), Tape.id)
        ).all()
        recent = session.scalars(
            select(IngestEvent).order_by(IngestEvent.started_at.desc(), IngestEvent.id.desc()).limit(10)
        ).all()
        recent_files = session.execute(
            select(FileRecord, Tape.barcode, Tape.name)
            .join(Tape, Tape.id == FileRecord.tape_id)
            .where(FileRecord.is_directory.is_(False))
            .order_by(FileRecord.modified_at.desc(), FileRecord.id.desc())
            .limit(10)
        ).all()
        return {
            "source_path": str(config.source_path),
            "source_path_exists": config.source_path.is_dir(),
            "ltfscopygui": _process_state(),
            "tape_count": len(tapes),
            "total_capacity_bytes": sum(item.capacity_bytes or 0 for item in tapes),
            "total_used_bytes": sum(item.used_bytes or 0 for item in tapes),
            "total_free_bytes": sum(item.free_bytes or 0 for item in tapes),
            "file_count": sum(item.file_count or 0 for item in tapes),
            "tapes": [_tape_payload(item) for item in tapes],
            "recent_ingest": [
                {
                    "id": event.id,
                    "source_file": event.source_file,
                    "status": event.status,
                    "event_type": event.event_type,
                    "started_at": event.started_at,
                    "error_message": event.error_message,
                }
                for event in recent
            ],
            "recent_files": [
                _file_payload(item, barcode, name) for item, barcode, name in recent_files
            ],
        }
    finally:
        session.close()


@router.get("/tapes")
def tapes(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    q: Optional[str] = None,
) -> dict:
    page, page_size, offset = _page_values(page, page_size)
    session = request.app.state.session_factory()
    try:
        query = select(Tape)
        count_query = select(func.count()).select_from(Tape)
        if q:
            pattern = "%%%s%%" % q
            condition = or_(
                Tape.name.ilike(pattern),
                Tape.notes.ilike(pattern),
                Tape.barcode.ilike(pattern),
                Tape.volume_uuid.ilike(pattern),
            )
            query = query.where(condition)
            count_query = count_query.where(condition)
        total = session.scalar(count_query) or 0
        rows = session.scalars(
            query.order_by(func.coalesce(Tape.name, Tape.barcode, Tape.volume_uuid), Tape.id)
            .offset(offset)
            .limit(page_size)
        ).all()
        return {
            "items": [_tape_payload(item) for item in rows],
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    finally:
        session.close()


@router.post("/tapes/import")
def upload_schema(request: Request, file: UploadFile = File(...)) -> dict:
    """Persist a browser-uploaded schema before importing it transactionally."""

    filename = Path(file.filename or "").name
    if not filename or filename in {".", ".."} or Path(filename).suffix.lower() != ".schema":
        file.file.close()
        raise HTTPException(status_code=400, detail="file must be a .schema file")

    upload_directory = request.app.state.config.database_path.parent / "uploads"
    upload_directory.mkdir(parents=True, exist_ok=True)
    temporary_path: Optional[Path] = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".schema-upload-",
            suffix=".schema",
            dir=str(upload_directory),
        )
        temporary_path = Path(temporary_name)
        digest = hashlib.sha256()
        with os.fdopen(descriptor, "wb") as output:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)

        # A content-derived path avoids overwriting a valid source with a failed upload.
        destination = upload_directory / (digest.hexdigest() + ".schema")
        if destination.exists():
            temporary_path.unlink()
            temporary_path = None
        else:
            os.replace(str(temporary_path), str(destination))
            temporary_path = None
        result = import_schema(
            request.app.state.engine,
            destination,
            config=request.app.state.config,
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail="could not store uploaded schema: %s" % exc)
    finally:
        file.file.close()
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                logger.warning("could not remove temporary upload %s", temporary_path)

    if result.status == "failed":
        raise HTTPException(status_code=422, detail=result.error_message)
    return result.__dict__


def _tape_detail_payload(session, tape: Tape) -> dict:
    report = session.scalars(
        select(MediaReport).where(MediaReport.tape_id == tape.id).order_by(MediaReport.parsed_at.desc())
    ).first()
    snapshot = session.get(TapeSnapshot, tape.active_snapshot_id) if tape.active_snapshot_id else None
    payload = _tape_payload(tape, report)
    payload["snapshot"] = {
        "id": snapshot.id,
        "source_file": snapshot.source_file,
        "source_size": snapshot.source_size,
        "source_mtime": snapshot.source_mtime,
        "generation": snapshot.generation,
        "update_time": snapshot.update_time,
        "partition": snapshot.partition,
        "start_block": snapshot.start_block,
        "status": snapshot.status,
    } if snapshot else None
    return payload


@router.get("/tapes/{tape_id}")
def tape_detail(tape_id: int, request: Request) -> dict:
    session = request.app.state.session_factory()
    try:
        tape = session.get(Tape, tape_id)
        if tape is None:
            raise HTTPException(status_code=404, detail="tape not found")
        return _tape_detail_payload(session, tape)
    finally:
        session.close()


def _metadata_value(values: dict, key: str, maximum: int):
    if key not in values:
        return False, None
    value = values[key]
    if value is not None and not isinstance(value, str):
        raise HTTPException(status_code=422, detail="%s must be a string or null" % key)
    normalized = value.strip() if value is not None else None
    if normalized and len(normalized) > maximum:
        raise HTTPException(status_code=422, detail="%s is too long" % key)
    return True, normalized or None


def _lto_generation_value(values: dict):
    if "lto_generation" not in values:
        return False, None
    value = values["lto_generation"]
    if value is None:
        return True, None
    if isinstance(value, bool) or not isinstance(value, int):
        raise HTTPException(status_code=422, detail="lto_generation must be an integer or null")
    if value < 1 or value > 99:
        raise HTTPException(status_code=422, detail="lto_generation must be between 1 and 99")
    return True, value


@router.put("/tapes/{tape_id}")
def update_tape(tape_id: int, request: Request, values: dict = Body(...)) -> dict:
    """Update user-managed tape metadata without changing its indexed snapshot."""

    unknown = set(values).difference({"name", "notes", "lto_generation"})
    if unknown:
        raise HTTPException(status_code=422, detail="unsupported tape fields: %s" % ", ".join(sorted(unknown)))
    has_name, name = _metadata_value(values, "name", 255)
    has_notes, notes = _metadata_value(values, "notes", 10000)
    has_lto_generation, lto_generation = _lto_generation_value(values)

    session = request.app.state.session_factory()
    try:
        with session.begin():
            tape = session.get(Tape, tape_id)
            if tape is None:
                raise HTTPException(status_code=404, detail="tape not found")
            if has_name:
                tape.name = name
            if has_notes:
                tape.notes = notes
            if has_lto_generation:
                tape.lto_generation = lto_generation
                tape.lto_generation_manual = True
                # Re-estimate capacity when the LTO generation is manually corrected
                # and no authoritative media report exists.  Media reports remain
                # the source of truth and are not overwritten by an estimate.
                if tape.capacity_source != "media_report":
                    has_report = session.scalar(
                        select(MediaReport.id).where(MediaReport.tape_id == tape.id).limit(1)
                    ) is not None
                    if not has_report:
                        try:
                            from ..services.capacity import estimate_tape_capacity

                            cap, free, source = estimate_tape_capacity(
                                tape.lto_generation, tape.used_bytes
                            )
                            if cap is not None:
                                tape.capacity_bytes = cap
                                tape.free_bytes = free
                                tape.capacity_source = source
                            else:
                                # Unknown generation -> no estimate
                                tape.capacity_bytes = None
                                tape.free_bytes = None
                                tape.capacity_source = "file_length_sum"
                        except Exception:
                            # Estimation must never break the metadata update
                            pass
            payload = _tape_detail_payload(session, tape)
        return payload
    finally:
        session.close()


@router.delete("/tapes/{tape_id}")
def remove_tape(tape_id: int, request: Request) -> dict:
    result = delete_tape(request.app.state.engine, tape_id)
    if result is None:
        raise HTTPException(status_code=404, detail="tape not found")
    return result


def _file_query(
    session,
    tape_id: Optional[int],
    q: Optional[str],
    extension: Optional[str],
    path: Optional[str],
):
    query = select(FileRecord, Tape.barcode, Tape.name).join(Tape, Tape.id == FileRecord.tape_id)
    count_query = select(func.count()).select_from(FileRecord)
    conditions = []
    if tape_id is not None:
        conditions.append(FileRecord.tape_id == tape_id)
    if q:
        pattern = "%%%s%%" % q
        conditions.append(or_(FileRecord.name.ilike(pattern), FileRecord.path.ilike(pattern)))
    if extension:
        normalized = extension if extension.startswith(".") else "." + extension
        conditions.append(FileRecord.extension == normalized.lower())
    if path is not None:
        conditions.append(FileRecord.parent_path == path.strip("/"))
    if conditions:
        query = query.where(*conditions)
        count_query = count_query.where(*conditions)
    return query, count_query


@router.get("/tapes/{tape_id}/files")
def tape_files(
    tape_id: int,
    request: Request,
    path: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict:
    started = time.perf_counter()
    page, page_size, offset = _page_values(page, page_size)
    session = request.app.state.session_factory()
    try:
        if session.get(Tape, tape_id) is None:
            raise HTTPException(status_code=404, detail="tape not found")
        query, count_query = _file_query(session, tape_id, None, None, path if path is not None else "")
        total = session.scalar(count_query) or 0
        rows = session.execute(
            query.order_by(FileRecord.is_directory.desc(), FileRecord.name, FileRecord.id).offset(offset).limit(page_size)
        ).all()
        elapsed_ms = (time.perf_counter() - started) * 1000
        threshold = getattr(request.app.state.config, "slow_search_threshold_ms", 800)
        if elapsed_ms >= threshold:
            try:
                client = request.client.host if request.client else "-"
            except Exception:
                client = "-"
            logger.warning(
                "slow browse tape_id=%s path=%r page=%s page_size=%s total=%s returned=%s duration_ms=%.1f client=%s",
                tape_id,
                path,
                page,
                page_size,
                total,
                len(rows),
                elapsed_ms,
                client,
            )
        return {
            "items": [_file_payload(item, barcode, name) for item, barcode, name in rows],
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    finally:
        session.close()


@router.get("/files/search")
def search_files(
    request: Request,
    q: Optional[str] = None,
    tape_id: Optional[int] = None,
    extension: Optional[str] = None,
    entry_type: str = Query("file", regex="^(all|file|directory)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort: str = Query("name"),
    order: str = Query("asc"),
) -> dict:
    started = time.perf_counter()
    page, page_size, offset = _page_values(page, page_size)
    session = request.app.state.session_factory()
    # pre-init for logging even if early exception
    terms: list[str] = []
    path_prefixes: list[str] = []
    exts_from_q: list[str] = []
    has_fallback = False
    all_extensions: list[str] = []
    total = 0
    returned = 0
    try:
        # Everything-like parsing: space=AND, quotes=phrase, ext:/path: prefixes.
        if q and q.strip():
            terms, path_prefixes, exts_from_q = _parse_search_query(q.strip())
        # Short-term fast path: LIKE with ORDER BY name is catastrophically slow
        # on 1.6M rows (2s -> 0.0003s when switching to ORDER BY id, see
        # benchmarks).  Detect terms that will fallback to LIKE.
        has_short_term = False
        try:
            from ..services.search_index import search_match as _search_match

            for _t in terms:
                _tt = _t.strip()
                if not _tt:
                    continue
                try:
                    _search_match(_tt)
                except ValueError:
                    has_short_term = True
                    break
                except Exception:
                    has_short_term = True
                    break
        except Exception:
            has_short_term = False

        if entry_type == "directory":
            all_extensions: list[str] = []
        else:
            explicit_exts = _split_extensions(extension)
            all_extensions = _normalize_extensions(exts_from_q + explicit_exts)

        # Base query with tape filter only; q/extension/path applied below.
        query, count_query = _file_query(session, tape_id, None, None, None)

        if all_extensions:
            if len(all_extensions) == 1:
                query = query.where(FileRecord.extension == all_extensions[0])
                count_query = count_query.where(FileRecord.extension == all_extensions[0])
            else:
                query = query.where(FileRecord.extension.in_(all_extensions))
                count_query = count_query.where(FileRecord.extension.in_(all_extensions))

        for prefix in path_prefixes:
            norm = prefix.replace("\\", "/").strip().strip("/")
            if not norm:
                continue
            cond = or_(
                FileRecord.path == norm,
                FileRecord.path.ilike(f"{norm}/%"),
                FileRecord.parent_path == norm,
                FileRecord.parent_path.ilike(f"{norm}/%"),
            )
            query = query.where(cond)
            count_query = count_query.where(cond)

        has_fallback = has_short_term
        for idx, term in enumerate(terms):
            term = term.strip()
            if not term:
                continue
            fts_applied = False
            try:
                from ..services.search_index import search_match

                table, match = search_match(term)
                exists = session.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                    {"name": table},
                ).scalar_one_or_none()
                if exists and match:
                    # Use distinct bind name per term to avoid collision.
                    param_name = f"fts_match_{idx}"
                    fts_where = text(
                        f"files.id IN (SELECT rowid FROM {table} WHERE {table} MATCH :{param_name})"
                    ).bindparams(**{param_name: match})
                    query = query.where(fts_where)
                    count_query = count_query.where(fts_where)
                    fts_applied = True
            except ValueError:
                fts_applied = False
            except Exception:
                fts_applied = False
            if not fts_applied:
                has_fallback = True
                pattern = f"%{term}%"
                condition = or_(FileRecord.name.ilike(pattern), FileRecord.path.ilike(pattern))
                query = query.where(condition)
                count_query = count_query.where(condition)
        if entry_type == "file":
            query = query.where(FileRecord.is_directory.is_(False))
            count_query = count_query.where(FileRecord.is_directory.is_(False))
        elif entry_type == "directory":
            query = query.where(FileRecord.is_directory.is_(True))
            count_query = count_query.where(FileRecord.is_directory.is_(True))
        # Fast path for short LIKE terms: ORDER BY name on 1.6M rows costs ~2.5s,
        # ORDER BY id + LIMIT is ~0.0003s.  For short terms the candidate set is
        # huge (c ~1.1M files) and exact global name ordering is not useful for
        # incremental typing; switch to id order (Everything-like incremental).
        if has_fallback:
            if order.lower() == "desc":
                query = query.order_by(FileRecord.id.desc())
            else:
                query = query.order_by(FileRecord.id.asc())
        else:
            sort_column = {
                "name": FileRecord.name,
                "path": FileRecord.path,
                "size": FileRecord.size_bytes,
                "modified": FileRecord.modified_at,
            }.get(sort, FileRecord.name)
            query = query.order_by(
                sort_column.desc() if order.lower() == "desc" else sort_column.asc(),
                FileRecord.id.desc() if order.lower() == "desc" else FileRecord.id.asc(),
            )
        if has_fallback:
            # Capped count avoids full scan for huge hit sets (c: 1.7s -> 0.02s).
            # We report up to 1001 to keep pagination usable while staying fast.
            where = count_query.whereclause
            if where is not None:
                sub = select(FileRecord.id).where(where).limit(1001).subquery()
            else:
                sub = select(FileRecord.id).limit(1001).subquery()
            total = session.scalar(select(func.count()).select_from(sub)) or 0
        else:
            total = session.scalar(count_query) or 0
        rows = session.execute(query.offset(offset).limit(page_size)).all()
        elapsed_ms = (time.perf_counter() - started) * 1000
        threshold = getattr(request.app.state.config, "slow_search_threshold_ms", 800)
        if elapsed_ms >= threshold:
            try:
                client = request.client.host if request.client else "-"
            except Exception:
                client = "-"
            # truncate long query for log readability
            q_log = (q[:200] + "…") if q and len(q) > 200 else q
            logger.warning(
                "slow search q=%r terms=%r path_prefixes=%r extensions=%r "
                "tape_id=%s ext_param=%r entry_type=%s sort=%s order=%s "
                "page=%s page_size=%s total=%s returned=%s has_fallback=%s duration_ms=%.1f client=%s",
                q_log,
                terms,
                path_prefixes,
                all_extensions,
                tape_id,
                extension,
                entry_type,
                sort,
                order,
                page,
                page_size,
                total,
                len(rows),
                has_fallback,
                elapsed_ms,
                client,
            )
        return {
            "items": [_file_payload(item, barcode, name) for item, barcode, name in rows],
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    finally:
        session.close()


@router.get("/files/recent")
def recent_files(request: Request, page_size: int = Query(50, ge=1, le=200)) -> dict:
    session = request.app.state.session_factory()
    try:
        rows = session.execute(
            select(FileRecord, Tape.barcode, Tape.name)
            .join(Tape, Tape.id == FileRecord.tape_id)
            .where(FileRecord.is_directory.is_(False))
            .order_by(FileRecord.modified_at.desc(), FileRecord.id.desc())
            .limit(page_size)
        ).all()
        return {
            "items": [_file_payload(item, barcode, name) for item, barcode, name in rows],
            "total": len(rows),
        }
    finally:
        session.close()


@router.get("/ingest")
def ingest_events(request: Request, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)) -> dict:
    page, page_size, offset = _page_values(page, page_size)
    session = request.app.state.session_factory()
    try:
        total = session.scalar(select(func.count()).select_from(IngestEvent)) or 0
        rows = session.scalars(
            select(IngestEvent).order_by(IngestEvent.started_at.desc(), IngestEvent.id.desc()).offset(offset).limit(page_size)
        ).all()
        return {
            "items": [
                {
                    "id": item.id,
                    "source_file": item.source_file,
                    "event_type": item.event_type,
                    "status": item.status,
                    "started_at": item.started_at,
                    "finished_at": item.finished_at,
                    "items_added": item.items_added,
                    "items_updated": item.items_updated,
                    "items_deleted": item.items_deleted,
                    "error_message": item.error_message,
                    "duration_ms": item.duration_ms,
                }
                for item in rows
            ],
            "page": page,
            "page_size": page_size,
            "total": total,
        }
    finally:
        session.close()


@router.get("/ingest/state")
def ingest_state(request: Request) -> dict:
    return request.app.state.scan_manager.state()


@router.get("/settings")
def get_settings(request: Request) -> dict:
    return settings_payload(request.app.state.config)


@router.put("/settings")
def put_settings(request: Request, values: dict = Body(...)) -> dict:
    try:
        new_config = with_runtime_settings(request.app.state.config, values)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not new_config.source_path.is_dir():
        raise HTTPException(status_code=422, detail="source_path must be an existing directory")

    session = request.app.state.session_factory()
    try:
        with session.begin():
            save_runtime_settings(session, values)
    finally:
        session.close()

    request.app.state.config = new_config
    request.app.state.scan_manager.update_config(new_config)
    request.app.state.watcher.update_config(new_config)
    return settings_payload(new_config)


@router.post("/ingest/scan")
def start_scan(request: Request, source_path: Optional[str] = None) -> dict:
    try:
        return request.app.state.scan_manager.start(Path(source_path) if source_path else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ingest/clear-schemas")
def clear_schema_files(request: Request) -> dict:
    """Delete source schema files without removing the indexed catalog."""

    watcher = request.app.state.watcher
    watcher.stop()
    try:
        return request.app.state.scan_manager.clear_schema_files()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        watcher.start()


@router.post("/ingest/import")
def import_one(request: Request, source_file: str, cm_file: Optional[str] = None) -> dict:
    source = Path(source_file)
    if source.suffix.lower() != ".schema":
        raise HTTPException(status_code=400, detail="source_file must be a .schema file")
    if not source.is_file():
        raise HTTPException(status_code=404, detail="schema file not found")
    result = import_schema(
        request.app.state.engine,
        source,
        config=request.app.state.config,
        cm_path=Path(cm_file) if cm_file else None,
    )
    if result.status == "failed":
        raise HTTPException(status_code=422, detail=result.error_message)
    return result.__dict__
