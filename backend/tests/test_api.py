from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import AppConfig
from backend.app.db.session import create_engine_for_config, initialize_database, session_factory
from backend.app.main import app
from backend.app.services.importer import import_schema


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "samples" / "fixtures" / "xm0001l5.schema"
CM = ROOT / "samples" / "fixtures" / "xm0001l5.cm"


def test_catalog_api_is_paginated(tmp_path: Path) -> None:
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "api.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "api.log",
        log_level="INFO",
        batch_size=100,
        stability_checks=1,
        stability_delay_seconds=0,
        startup_scan=False,
    )
    engine = create_engine_for_config(config)
    initialize_database(engine)
    import_schema(engine, SCHEMA, config, CM)

    old_config = app.state.config
    old_engine = app.state.engine
    old_factory = app.state.session_factory
    app.state.config = config
    app.state.engine = engine
    app.state.session_factory = session_factory(engine)
    try:
        with TestClient(app) as client:
            tapes = client.get("/api/tapes?page_size=1")
            search = client.get("/api/files/search?q=报告&page_size=1")
            details = client.get("/api/tapes/1/files?page_size=2")
        assert tapes.status_code == 200
        assert tapes.json()["total"] == 1
        assert search.json()["items"][0]["path"] == "资料 2026/报告.final.ZIP"
        assert details.json()["total"] == 2
    finally:
        app.state.config = old_config
        app.state.engine = old_engine
        app.state.session_factory = old_factory


def test_settings_api_persists_runtime_values(tmp_path: Path) -> None:
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "settings-api.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "settings-api.log",
        log_level="INFO",
        batch_size=100,
        stability_checks=1,
        stability_delay_seconds=0,
        startup_scan=False,
        watch_enabled=False,
        periodic_scan_seconds=0,
    )
    engine = create_engine_for_config(config)
    initialize_database(engine)
    old_config = app.state.config
    old_engine = app.state.engine
    old_factory = app.state.session_factory
    app.state.config = config
    app.state.engine = engine
    app.state.session_factory = session_factory(engine)
    try:
        with TestClient(app) as client:
            response = client.put(
                "/api/settings",
                json={"batch_size": 25, "watch_enabled": False, "periodic_scan_seconds": 0},
            )
            assert response.status_code == 200
            assert response.json()["batch_size"] == 25
            assert response.json()["watch_enabled"] is False
    finally:
        app.state.config = old_config
        app.state.engine = old_engine
        app.state.session_factory = old_factory
