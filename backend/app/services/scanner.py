"""Recursive source scanner and single background import worker."""

import logging
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..config import AppConfig
from ..db.models import IngestEvent, SchemaSource
from ..db.session import session_factory
from .importer import ImportResult, import_schema


logger = logging.getLogger(__name__)


@dataclass
class ScanState:
    status: str = "idle"
    root_path: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    discovered: int = 0
    processed: int = 0
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0
    current_file: Optional[str] = None
    last_error: Optional[str] = None
    results: list = field(default_factory=list)


def _now() -> datetime:
    return datetime.utcnow()


def _iter_schema_files(root: Path) -> Iterator[Path]:
    for directory, _subdirectories, filenames in __import__("os").walk(str(root)):
        for filename in sorted(filenames):
            if filename.lower().endswith(".schema"):
                yield Path(directory) / filename


class ScanManager:
    """Owns one executor so scans and imports cannot write concurrently."""

    def __init__(self, engine: Engine, config: AppConfig) -> None:
        self.engine = engine
        self.config = config
        self._lock = threading.Lock()
        self._executor: Optional[ThreadPoolExecutor] = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ltfs-ingest"
        )
        self._future: Optional[Future] = None
        self._state = ScanState()
        self._pending_jobs = 0

    def state(self) -> dict:
        with self._lock:
            value = asdict(self._state)
            value["results"] = list(value["results"][-20:])
            return value

    def _submit_locked(self, function, *args) -> Future:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ltfs-ingest")
        return self._executor.submit(function, *args)

    def start(self, root_path: Optional[Path] = None) -> dict:
        root = Path(root_path or self.config.source_path)
        if not root.is_dir():
            raise ValueError("scan root does not exist or is not a directory: %s" % root)
        with self._lock:
            if self._state.status == "running":
                value = asdict(self._state)
                value["results"] = list(value["results"][-20:])
                return value
            self._state = ScanState(status="running", root_path=str(root.resolve()), started_at=_now())
            self._pending_jobs = 1
            self._future = self._submit_locked(self._run, root)
            return asdict(self._state)

    def run_once(self, root_path: Optional[Path] = None) -> dict:
        """Run synchronously for deterministic tests and maintenance scripts."""
        root = Path(root_path or self.config.source_path)
        if not root.is_dir():
            raise ValueError("scan root does not exist or is not a directory: %s" % root)
        with self._lock:
            if self._state.status == "running":
                raise RuntimeError("scan already running")
            self._state = ScanState(status="running", root_path=str(root.resolve()), started_at=_now())
            self._pending_jobs = 1
        self._run(root)
        return self.state()

    def clear_schema_files(self, root_path: Optional[Path] = None) -> dict:
        """Remove source schema files after queued imports have completed."""

        root = Path(root_path or self.config.source_path)
        if not root.is_dir():
            raise ValueError("scan root does not exist or is not a directory: %s" % root)
        with self._lock:
            future = self._submit_locked(self._clear_schema_files, root)
        return future.result()

    @staticmethod
    def _clear_schema_files(root: Path) -> dict:
        deleted = 0
        failures = []
        for directory, _subdirectories, filenames in os.walk(str(root)):
            for filename in filenames:
                if not filename.lower().endswith(".schema"):
                    continue
                source = Path(directory) / filename
                try:
                    source.unlink()
                    deleted += 1
                except OSError as exc:
                    failures.append("%s: %s" % (source, exc))

        if failures:
            raise OSError(
                "could not remove %d schema file(s); %d removed: %s"
                % (len(failures), deleted, "; ".join(failures[:3]))
            )
        return {
            "status": "cleared",
            "root_path": str(root.resolve()),
            "files_deleted": deleted,
        }

    def enqueue_file(self, source: Path, force: bool = False) -> bool:
        """Queue one stable source for the same serial import executor."""
        source = Path(source)
        if not source.is_file() or source.suffix.lower() != ".schema":
            return False
        with self._lock:
            if self._state.status != "running" or self._future is None or self._future.done():
                self._state = ScanState(
                    status="running",
                    root_path=str(source.parent.resolve()),
                    started_at=_now(),
                )
                self._pending_jobs = 0
            self._state.discovered += 1
            self._state.current_file = str(source)
            self._pending_jobs += 1
            self._future = self._submit_locked(self._run_one, source, force)
        return True

    def update_config(self, config: AppConfig) -> None:
        with self._lock:
            self.config = config

    def update_engine(self, engine: Engine) -> None:
        with self._lock:
            self.engine = engine

    def enqueue_deleted(self, source: Path) -> bool:
        """Record a missing source without removing its last valid snapshot."""
        source = Path(source)
        if source.suffix.lower() != ".schema":
            return False
        with self._lock:
            if self._state.status != "running" or self._future is None or self._future.done():
                self._state = ScanState(
                    status="running",
                    root_path=str(source.parent.resolve()),
                    started_at=_now(),
                )
                self._pending_jobs = 0
            self._state.discovered += 1
            self._state.current_file = str(source)
            self._pending_jobs += 1
            self._future = self._submit_locked(self._mark_missing, source)
        return True

    def _mark_missing(self, source: Path) -> None:
        started = _now()
        session = session_factory(self.engine)()
        try:
            with session.begin():
                record = session.scalar(
                    select(SchemaSource).where(SchemaSource.source_file == str(source.resolve()))
                )
                if record is not None:
                    record.last_status = "missing"
                    record.last_seen_at = _now()
                session.add(
                    IngestEvent(
                        source_file=str(source.resolve()),
                        event_type="source_missing",
                        status="missing",
                        started_at=started,
                        finished_at=_now(),
                        duration_ms=max(0, int((_now() - started).total_seconds() * 1000)),
                    )
                )
            with self._lock:
                self._state.processed += 1
                self._state.skipped += 1
        except Exception as exc:
            logger.exception("could not mark missing source")
            with self._lock:
                self._state.processed += 1
                self._state.failed += 1
                self._state.last_error = str(exc)
        finally:
            with self._lock:
                self._pending_jobs = max(0, self._pending_jobs - 1)
                if self._pending_jobs == 0:
                    self._state.status = "completed"
                    self._state.finished_at = _now()
                    self._state.current_file = None

    def _run_one(self, source: Path, force: bool = False) -> None:
        try:
            result = (
                import_schema(
                    self.engine,
                    source,
                    config=self.config,
                    cm_path=source.with_suffix(".cm"),
                    force=force,
                )
                if self._stable(source)
                else ImportResult(
                    "failed", str(source.resolve()), error_message="source file changed while scanning"
                )
            )
            with self._lock:
                self._state.processed += 1
                if result.status == "success":
                    self._state.succeeded += 1
                elif result.status in {"duplicate", "stale"}:
                    self._state.skipped += 1
                else:
                    self._state.failed += 1
                    self._state.last_error = result.error_message
                self._state.results.append(asdict(result))
        except Exception as exc:
            logger.exception("queued source import failed")
            with self._lock:
                self._state.processed += 1
                self._state.failed += 1
                self._state.last_error = str(exc)
        finally:
            with self._lock:
                self._pending_jobs = max(0, self._pending_jobs - 1)
                if self._pending_jobs == 0:
                    self._state.status = "completed"
                    self._state.finished_at = _now()
                    self._state.current_file = None

    def _stable(self, source: Path) -> bool:
        previous = None
        for _ in range(self.config.stability_checks):
            try:
                stat_result = source.stat()
            except OSError:
                return False
            current = (stat_result.st_size, stat_result.st_mtime_ns)
            if previous is not None and current != previous:
                return False
            previous = current
            if self.config.stability_delay_seconds > 0:
                time.sleep(self.config.stability_delay_seconds)
        return True

    def _run(self, root: Path) -> None:
        try:
            for source in _iter_schema_files(root):
                with self._lock:
                    self._state.discovered += 1
                    self._state.current_file = str(source)
                if not self._stable(source):
                    result = ImportResult(
                        "failed", str(source.resolve()), error_message="source file changed while scanning"
                    )
                else:
                    result = import_schema(
                        self.engine,
                        source,
                        config=self.config,
                        cm_path=source.with_suffix(".cm"),
                    )
                with self._lock:
                    self._state.processed += 1
                    if result.status == "success":
                        self._state.succeeded += 1
                    elif result.status in {"duplicate", "stale"}:
                        self._state.skipped += 1
                    else:
                        self._state.failed += 1
                        self._state.last_error = result.error_message
                    self._state.results.append(asdict(result))
        except Exception as exc:
            logger.exception("source scan failed")
            with self._lock:
                self._state.failed += 1
                self._state.last_error = str(exc)
        finally:
            with self._lock:
                self._pending_jobs = max(0, self._pending_jobs - 1)
                if self._pending_jobs == 0:
                    self._state.status = "completed"
                    self._state.finished_at = _now()
                    self._state.current_file = None

    def shutdown(self) -> None:
        with self._lock:
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=True)
