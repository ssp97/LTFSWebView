from pathlib import Path

from sqlalchemy import select

from backend.app.config import AppConfig
from backend.app.db.models import AppSetting
from backend.app.db.session import create_engine_for_config, initialize_database, session_factory
from backend.app.services.settings import load_runtime_config, save_runtime_settings


def test_runtime_settings_round_trip(tmp_path: Path) -> None:
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "settings.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "settings.log",
        log_level="INFO",
        batch_size=100,
        stability_checks=1,
        stability_delay_seconds=0,
        startup_scan=False,
        watch_enabled=False,
        watch_debounce_seconds=2,
        periodic_scan_seconds=0,
    )
    engine = create_engine_for_config(config)
    initialize_database(engine)
    session = session_factory(engine)()
    try:
        with session.begin():
            save_runtime_settings(session, {"batch_size": 25, "watch_enabled": True})
        loaded = load_runtime_config(session, config)
        assert loaded.batch_size == 25
        assert loaded.watch_enabled is True
        assert session.scalar(select(AppSetting.key).where(AppSetting.key == "batch_size")) == "batch_size"
    finally:
        session.close()
