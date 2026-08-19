from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import AppConfig
from backend.app.db.models import FileRecord, MediaReport, SchemaSource, Tape, TapeSnapshot
from backend.app.db.session import create_engine_for_config, initialize_database, session_factory
from backend.app.main import app
from backend.app.services.importer import import_schema
from backend.app.services.scanner import ScanManager
from backend.app.services.watcher import SourceWatcher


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
            folders = client.get(
                "/api/files/search?q=资料&entry_type=directory&extension=.zip&page_size=1"
            )
            assert details.json()["total"] == 2
            assert folders.status_code == 200
            assert folders.json()["total"] == 1
            assert folders.json()["items"][0]["path"] == "资料 2026"
            assert folders.json()["items"][0]["is_directory"] is True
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


def test_catalog_can_upload_and_delete_tape(tmp_path: Path) -> None:
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "catalog-actions.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "catalog-actions.log",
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
            uploaded = client.post(
                "/api/tapes/import",
                files={"file": ("uploaded.schema", SCHEMA.read_bytes(), "application/xml")},
            )
            assert uploaded.status_code == 200
            assert uploaded.json()["status"] == "success"
            tape_id = uploaded.json()["tape_id"]
            assert client.get("/api/tapes/%d" % tape_id).json()["lto_generation"] == 5

            updated = client.put(
                "/api/tapes/%d" % tape_id,
                json={"name": "项目归档", "notes": "放在 3 号柜。\n仅供检索。"},
            )
            assert updated.status_code == 200
            assert updated.json()["name"] == "项目归档"
            assert updated.json()["notes"] == "放在 3 号柜。\n仅供检索。"
            updated = client.put("/api/tapes/%d" % tape_id, json={"lto_generation": None})
            assert updated.status_code == 200
            assert updated.json()["lto_generation"] is None
            assert client.get("/api/tapes?q=项目").json()["total"] == 1
            assert client.get("/api/tapes/%d" % tape_id).json()["name"] == "项目归档"
            assert client.get("/api/files/search?q=readme").json()["items"][0]["tape_name"] == "项目归档"

            deleted = client.delete("/api/tapes/%d" % tape_id)
            assert deleted.status_code == 200
            assert deleted.json()["status"] == "deleted"
            assert client.get("/api/tapes/%d" % tape_id).status_code == 404

        session = session_factory(engine)()
        try:
            assert session.scalar(select(Tape).where(Tape.id == tape_id)) is None
            assert session.scalar(select(FileRecord).where(FileRecord.tape_id == tape_id)) is None
            assert session.scalar(select(TapeSnapshot).where(TapeSnapshot.tape_id == tape_id)) is None
            assert session.scalar(select(MediaReport).where(MediaReport.tape_id == tape_id)) is None
            assert session.scalar(select(SchemaSource)) is None
        finally:
            session.close()
    finally:
        app.state.config = old_config
        app.state.engine = old_engine
        app.state.session_factory = old_factory


def test_ingest_can_clear_source_schema_files(tmp_path: Path) -> None:
    source = tmp_path / "schema"
    source.mkdir()
    (source / "one.schema").write_bytes(SCHEMA.read_bytes())
    (source / "report.cm").write_bytes(CM.read_bytes())
    config = AppConfig(
        project_root=tmp_path,
        source_path=source,
        database_path=tmp_path / "clear-schema.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "clear-schema.log",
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
    import_schema(engine, source / "one.schema", config)
    manager = ScanManager(engine, config)
    watcher = SourceWatcher(manager, config)
    old_config = app.state.config
    old_engine = app.state.engine
    old_factory = app.state.session_factory
    old_manager = app.state.scan_manager
    old_watcher = app.state.watcher
    app.state.config = config
    app.state.engine = engine
    app.state.session_factory = session_factory(engine)
    app.state.scan_manager = manager
    app.state.watcher = watcher
    try:
        with TestClient(app) as client:
            response = client.post("/api/ingest/clear-schemas")
            assert response.status_code == 200
            assert response.json()["files_deleted"] == 1
            assert not (source / "one.schema").exists()
            assert (source / "report.cm").exists()
            session = session_factory(engine)()
            try:
                assert session.scalar(select(Tape)) is not None
            finally:
                session.close()
    finally:
        app.state.config = old_config
        app.state.engine = old_engine
        app.state.session_factory = old_factory
        app.state.scan_manager = old_manager
        app.state.watcher = old_watcher
