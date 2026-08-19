"""Debounced watchdog integration for schema and media-report changes."""

import logging
import threading
from pathlib import Path
from typing import Dict, Optional

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from ..config import AppConfig
from .scanner import ScanManager


logger = logging.getLogger(__name__)


def _is_source(path: str) -> bool:
    return Path(path).suffix.lower() in {".schema", ".cm"}


class _SourceEventHandler(FileSystemEventHandler):
    def __init__(self, watcher: "SourceWatcher") -> None:
        self.watcher = watcher

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self.watcher.enqueue(event.src_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self.watcher.enqueue(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self.watcher.enqueue_deleted(event.src_path)
        self.watcher.enqueue(event.dest_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self.watcher.enqueue_deleted(event.src_path)


class SourceWatcher:
    """Watch source files without parsing or touching the database in callbacks."""

    def __init__(self, scan_manager: ScanManager, config: AppConfig) -> None:
        self.scan_manager = scan_manager
        self.config = config
        self._observer: Optional[Observer] = None
        self._timers: Dict[str, threading.Timer] = {}
        self._force_paths = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._periodic_thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.stop()
        self._stop.clear()
        if not self.config.watch_enabled or not self.config.source_path.is_dir():
            logger.info("source watcher disabled or source path is unavailable")
            return
        observer = Observer()
        observer.schedule(_SourceEventHandler(self), str(self.config.source_path), recursive=True)
        observer.start()
        self._observer = observer
        if self.config.periodic_scan_seconds > 0:
            self._periodic_thread = threading.Thread(
                target=self._periodic_scan,
                name="ltfs-periodic-scan",
                daemon=True,
            )
            self._periodic_thread.start()
        logger.info("source watcher started at %s", self.config.source_path)

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            timers = list(self._timers.values())
            self._timers.clear()
            self._force_paths.clear()
        for timer in timers:
            timer.cancel()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
        if self._periodic_thread is not None and self._periodic_thread is not threading.current_thread():
            self._periodic_thread.join(timeout=5)
            self._periodic_thread = None

    def update_config(self, config: AppConfig) -> None:
        self.config = config
        self.scan_manager.update_config(config)
        self.start()

    def enqueue(self, path: str) -> None:
        source = Path(path)
        if not _is_source(str(source)):
            return
        force = source.suffix.lower() == ".cm"
        if source.suffix.lower() == ".cm":
            source = source.with_suffix(".schema")
        key = str(source.resolve())
        with self._lock:
            previous = self._timers.pop(key, None)
            if previous is not None:
                previous.cancel()
            if force:
                self._force_paths.add(key)
            timer = threading.Timer(self.config.watch_debounce_seconds, self._dispatch, args=(source, key))
            timer.daemon = True
            self._timers[key] = timer
            timer.start()

    def enqueue_deleted(self, path: str) -> None:
        source = Path(path)
        if source.suffix.lower() != ".schema":
            return
        key = str(source.resolve())
        with self._lock:
            previous = self._timers.pop(key, None)
            if previous is not None:
                previous.cancel()
            timer = threading.Timer(self.config.watch_debounce_seconds, self._dispatch_deleted, args=(source, key))
            timer.daemon = True
            self._timers[key] = timer
            timer.start()

    def _dispatch(self, source: Path, key: str) -> None:
        with self._lock:
            self._timers.pop(key, None)
            force = key in self._force_paths
            self._force_paths.discard(key)
        if not self._stop.is_set() and source.is_file():
            self.scan_manager.enqueue_file(source, force=force)

    def _dispatch_deleted(self, source: Path, key: str) -> None:
        with self._lock:
            self._timers.pop(key, None)
        if not self._stop.is_set():
            self.scan_manager.enqueue_deleted(source)

    def _periodic_scan(self) -> None:
        while not self._stop.wait(self.config.periodic_scan_seconds):
            try:
                self.scan_manager.start(self.config.source_path)
            except (RuntimeError, ValueError):
                logger.debug("periodic source scan skipped", exc_info=True)
