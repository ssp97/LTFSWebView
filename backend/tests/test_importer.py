from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import select

from backend.app.config import AppConfig
from backend.app.db.models import FileRecord, IngestEvent, Tape
from backend.app.db.session import create_engine_for_config, initialize_database, session_factory
from backend.app.services.importer import import_schema
from backend.app.services.scanner import ScanManager


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "samples" / "fixtures" / "xm0001l5.schema"
CM = ROOT / "samples" / "fixtures" / "xm0001l5.cm"


def _database(tmp_path: Path):
    config = AppConfig(
        project_root=tmp_path,
        source_path=tmp_path,
        database_path=tmp_path / "ltfs.db",
        host="127.0.0.1",
        port=8080,
        log_path=tmp_path / "app.log",
        log_level="INFO",
        batch_size=1,
        stability_checks=1,
        stability_delay_seconds=0,
        startup_scan=False,
    )
    engine = create_engine_for_config(config)
    initialize_database(engine)
    return config, engine


def test_import_replaces_snapshot_and_duplicate_is_ignored(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    first = import_schema(engine, SCHEMA, config, CM)
    duplicate = import_schema(engine, SCHEMA, config, CM)

    assert first.status == "success"
    assert first.file_count == 2
    assert first.directory_count == 1
    assert duplicate.status == "duplicate"

    session = session_factory(engine)()
    try:
        tape = session.scalar(select(Tape))
        rows = session.scalars(select(FileRecord).where(FileRecord.tape_id == tape.id)).all()
        assert tape.barcode == "XM0001L5"
        assert tape.lto_generation == 5
        assert tape.lto_generation_manual is False
        assert tape.capacity_source == "media_report"
        assert {row.path for row in rows} == {"readme.txt", "资料 2026", "资料 2026/报告.final.ZIP"}
        assert session.scalar(select(IngestEvent.status).order_by(IngestEvent.id.desc())) == "duplicate"
    finally:
        session.close()


def test_import_infers_lto_generation_without_media_report(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    source = tmp_path / "without-report.schema"
    source.write_bytes(SCHEMA.read_bytes())

    assert import_schema(engine, source, config).status == "success"
    session = session_factory(engine)()
    try:
        tape = session.scalar(select(Tape))
        assert tape.lto_generation == 5
        assert tape.lto_generation_manual is False
    finally:
        session.close()


def test_manual_lto_generation_survives_reimport(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    assert import_schema(engine, SCHEMA, config).status == "success"

    session = session_factory(engine)()
    try:
        with session.begin():
            tape = session.scalar(select(Tape))
            tape.lto_generation = None
            tape.lto_generation_manual = True
    finally:
        session.close()

    assert import_schema(engine, SCHEMA, config, force=True).status == "success"
    session = session_factory(engine)()
    try:
        tape = session.scalar(select(Tape))
        assert tape.lto_generation is None
        assert tape.lto_generation_manual is True
    finally:
        session.close()


def test_stale_snapshot_does_not_replace_active_data(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    assert import_schema(engine, SCHEMA, config, CM).status == "success"

    stale = tmp_path / "stale.schema"
    stale.write_text(SCHEMA.read_text(encoding="utf-8").replace("<generationnumber>4</generationnumber>", "<generationnumber>3</generationnumber>"), encoding="utf-8")
    result = import_schema(engine, stale, config)

    assert result.status == "stale"
    session = session_factory(engine)()
    try:
        tape = session.scalar(select(Tape))
        assert tape.generation == 4
        assert session.scalar(select(FileRecord.path).where(FileRecord.tape_id == tape.id)) == "readme.txt"
    finally:
        session.close()


def test_import_preserves_user_tape_metadata(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    assert import_schema(engine, SCHEMA, config, CM).status == "success"

    session = session_factory(engine)()
    try:
        with session.begin():
            tape = session.scalar(select(Tape))
            tape.name = "项目归档"
            tape.notes = "不要覆盖"
    finally:
        session.close()

    assert import_schema(engine, SCHEMA, config, CM, force=True).status == "success"
    session = session_factory(engine)()
    try:
        tape = session.scalar(select(Tape))
        assert tape.name == "项目归档"
        assert tape.notes == "不要覆盖"
    finally:
        session.close()


def test_failed_parse_keeps_previous_snapshot(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    assert import_schema(engine, SCHEMA, config, CM).status == "success"
    broken = tmp_path / "broken.schema"
    broken.write_text("<ltfsindex version=\"2.4.0\"><directory>", encoding="utf-8")

    result = import_schema(engine, broken, config)

    assert result.status == "failed"
    session = session_factory(engine)()
    try:
        assert session.scalar(select(Tape.file_count)) == 2
        assert session.scalar(select(FileRecord.path).where(FileRecord.name == "readme.txt")) == "readme.txt"
        assert session.scalar(select(IngestEvent.status).order_by(IngestEvent.id.desc())) == "failed"
    finally:
        session.close()


def test_scanner_discovers_schema_files_and_imports_serially(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    source_root = tmp_path / "source"
    source_root.mkdir()
    (source_root / "nested").mkdir()
    (source_root / "nested" / "fixture.schema").write_bytes(SCHEMA.read_bytes())
    (source_root / "nested" / "fixture.cm").write_bytes(CM.read_bytes())

    manager = ScanManager(engine, config)
    try:
        state = manager.run_once(source_root)
    finally:
        manager.shutdown()

    assert state["status"] == "completed"
    assert state["discovered"] == 1
    assert state["succeeded"] == 1
    assert state["failed"] == 0


def test_scanner_clears_schema_files_but_preserves_media_reports(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    source_root = tmp_path / "source"
    source_root.mkdir()
    (source_root / "nested").mkdir()
    (source_root / "nested" / "one.schema").write_bytes(SCHEMA.read_bytes())
    (source_root / "two.SCHEMA").write_bytes(SCHEMA.read_bytes())
    (source_root / "nested" / "one.cm").write_bytes(CM.read_bytes())
    manager = ScanManager(engine, config)
    try:
        result = manager.clear_schema_files(source_root)
    finally:
        manager.shutdown()

    assert result["status"] == "cleared"
    assert result["files_deleted"] == 2
    assert not (source_root / "nested" / "one.schema").exists()
    assert not (source_root / "two.SCHEMA").exists()
    assert (source_root / "nested" / "one.cm").exists()


def test_concurrent_multithreaded_imports_do_not_leak_staging_attachments(tmp_path: Path) -> None:
    config, engine = _database(tmp_path)
    template = SCHEMA.read_text(encoding="utf-8")
    sources = []
    for index in range(6):
        barcode = f"MT{index:04d}L5"
        schema_path = tmp_path / f"{barcode}.schema"
        schema_path.write_text(
            template.replace("XM0001L5", barcode).replace(
                "fixture-volume-0001", f"fixture-volume-mt-{index:04d}"
            ),
            encoding="utf-8",
        )
        sources.append(schema_path)

    with ThreadPoolExecutor(max_workers=6) as executor:
        first_round = list(executor.map(lambda path: import_schema(engine, path, config), sources))
    assert all(item.status == "success" for item in first_round), first_round

    # Force a second concurrent round reusing pooled connections to verify DETACH succeeded.
    with ThreadPoolExecutor(max_workers=6) as executor:
        second_round = list(
            executor.map(lambda path: import_schema(engine, path, config, force=True), sources)
        )
    assert all(item.status == "success" for item in second_round), second_round

    assert list(tmp_path.glob("ltfs-staging-*.db")) == []

    session = session_factory(engine)()
    try:
        tapes = session.scalars(select(Tape)).all()
        assert len(tapes) == 6
        assert all(tape.file_count == 2 and tape.directory_count == 1 for tape in tapes)
    finally:
        session.close()
