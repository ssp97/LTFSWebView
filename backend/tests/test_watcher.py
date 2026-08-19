from pathlib import Path

from backend.app.config import AppConfig
from backend.app.db.session import create_engine_for_config, initialize_database
from backend.app.services.scanner import ScanManager
from backend.app.services.watcher import SourceWatcher


def test_watcher_maps_cm_events_to_schema_and_debounces(tmp_path: Path) -> None:
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "watch.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "watch.log",
        log_level="INFO",
        batch_size=1,
        stability_checks=1,
        stability_delay_seconds=0,
        startup_scan=False,
        watch_enabled=False,
        watch_debounce_seconds=60,
        periodic_scan_seconds=0,
    )
    engine = create_engine_for_config(config)
    initialize_database(engine)
    manager = ScanManager(engine, config)
    watcher = SourceWatcher(manager, config)
    schema = tmp_path / "sample.schema"
    schema.write_text("x", encoding="utf-8")
    cm = tmp_path / "sample.cm"
    cm.write_text("x", encoding="utf-8")

    try:
        # A media-report event must enqueue its matching schema, not parse .cm.
        watcher.enqueue(str(cm))
        assert list(watcher._timers.keys()) == [str(schema.resolve())]
        watcher.enqueue(str(cm))
        assert len(watcher._timers) == 1
    finally:
        watcher.stop()
        manager.shutdown()
