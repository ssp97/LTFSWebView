"""Local performance measurements for the SQLite catalog and search index."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from backend.app.config import AppConfig
from backend.app.db.session import create_engine_for_config, initialize_database
from backend.app.services.importer import import_schema
from backend.app.services.search_index import rebuild_search_index, search_match


def _connect_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect("file:%s?mode=ro" % path.resolve().as_posix(), uri=True)


def _measure_query(connection: sqlite3.Connection, label: str, sql: str, value: str) -> None:
    started = time.perf_counter()
    rows = connection.execute(sql, (value,)).fetchall()
    elapsed = time.perf_counter() - started
    print("query", label, "seconds=%.4f" % elapsed, "rows=%d" % len(rows))


def _fts_phrase(value: str) -> str:
    return '"%s"' % value.replace('"', '""')


def measure_current_database(path: Path) -> None:
    connection = _connect_read_only(path)
    try:
        print("database", path.resolve())
        for table in ("tapes", "tape_snapshots", "files", "ingest_events"):
            print("count", table, connection.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0])

        queries = (
            (
                "like-chinese",
                "SELECT id FROM files WHERE lower(name) LIKE lower(?) OR lower(path) LIKE lower(?) "
                "ORDER BY name LIMIT 50",
                "%%%s%%" % "\u62a5\u544a",
            ),
            (
                "like-ascii",
                "SELECT id FROM files WHERE lower(name) LIKE lower(?) OR lower(path) LIKE lower(?) "
                "ORDER BY name LIMIT 50",
                "%Words%",
            ),
            (
                "recent",
                "SELECT id FROM files WHERE is_directory = 0 ORDER BY modified_at DESC, id DESC LIMIT 50",
                "",
            ),
        )
        for label, sql, value in queries:
            if "LIKE" in sql:
                started = time.perf_counter()
                rows = connection.execute(sql, (value, value)).fetchall()
                elapsed = time.perf_counter() - started
            else:
                started = time.perf_counter()
                rows = connection.execute(sql).fetchall()
                elapsed = time.perf_counter() - started
            print("query", label, "seconds=%.4f" % elapsed, "rows=%d" % len(rows))
    finally:
        connection.close()


def measure_fts(path: Path) -> None:
    temporary = Path(tempfile.mkdtemp(prefix="ltfs-fts-benchmark-"))
    clone = temporary / "catalog.db"
    source = _connect_read_only(path)
    target = sqlite3.connect(str(clone))
    try:
        started = time.perf_counter()
        source.backup(target)
        print("backup seconds=%.3f" % (time.perf_counter() - started))
        source.close()
        source = None

        started = time.perf_counter()
        target.execute(
            "CREATE VIRTUAL TABLE file_search USING fts5("
            "name, path, content='files', content_rowid='id', tokenize='trigram')"
        )
        target.execute("INSERT INTO file_search(file_search) VALUES ('rebuild')")
        target.commit()
        print("fts-build seconds=%.3f" % (time.perf_counter() - started))

        for label, value in (
            ("fts-chinese-short", "\u62a5\u544a"),
            ("fts-chinese", "\u62a5\u544a.final"),
            ("fts-ascii", "Words"),
            ("fts-path", "3D-Studio"),
        ):
            _measure_query(
                target,
                label,
                "SELECT rowid FROM file_search WHERE file_search MATCH ? LIMIT 50",
                _fts_phrase(value),
            )
        target.close()
        target = None
        print("fts-clone-mb=%.1f" % (clone.stat().st_size / 1048576))
    finally:
        if source is not None:
            source.close()
        if target is not None:
            target.close()
        shutil.rmtree(temporary, ignore_errors=True)


def measure_compact_fts(path: Path) -> None:
    """Measure a contentless, single-column FTS index."""

    temporary = Path(tempfile.mkdtemp(prefix="ltfs-compact-fts-benchmark-"))
    clone = temporary / "catalog.db"
    source = _connect_read_only(path)
    target = sqlite3.connect(str(clone))
    try:
        started = time.perf_counter()
        source.backup(target)
        source.close()
        source = None
        print("compact-backup seconds=%.3f" % (time.perf_counter() - started))
        started = time.perf_counter()
        target.execute(
            "CREATE VIRTUAL TABLE file_search_compact USING fts5("
            "search_text, content='', detail=none, tokenize='trigram')"
        )
        target.execute(
            "INSERT INTO file_search_compact(rowid, search_text) "
            "SELECT id, coalesce(name, '') || ' ' || coalesce(path, '') FROM files"
        )
        target.commit()
        print("compact-build seconds=%.3f" % (time.perf_counter() - started))
        for label, value in (
            ("compact-chinese", "\u62a5\u544a"),
            ("compact-ascii", "Words"),
            ("compact-path", "3D-Studio"),
        ):
            started = time.perf_counter()
            rows = target.execute(
                "SELECT rowid FROM file_search_compact WHERE file_search_compact MATCH ? LIMIT 50",
                (value,),
            ).fetchall()
            print(
                "compact-query",
                label,
                "seconds=%.4f" % (time.perf_counter() - started),
                "rows=%d" % len(rows),
            )
        target.close()
        target = None
        print("compact-clone-mb=%.1f" % (clone.stat().st_size / 1048576))
    finally:
        if source is not None:
            source.close()
        if target is not None:
            target.close()
        shutil.rmtree(temporary, ignore_errors=True)


def measure_hybrid_search_index(path: Path) -> None:
    temporary = Path(tempfile.mkdtemp(prefix="ltfs-hybrid-search-benchmark-"))
    clone = temporary / "catalog.db"
    source = _connect_read_only(path)
    target = sqlite3.connect(str(clone))
    try:
        started = time.perf_counter()
        source.backup(target)
        source.close()
        source = None
        print("hybrid-backup seconds=%.3f" % (time.perf_counter() - started))
        started = time.perf_counter()
        rebuild_search_index(target)
        print("hybrid-build seconds=%.3f" % (time.perf_counter() - started))
        for label, value in (
            ("hybrid-cjk-short", "报告"),
            ("hybrid-cjk-long", "报告.final"),
            ("hybrid-ascii", "Words"),
        ):
            table, match = search_match(value)
            started = time.perf_counter()
            rows = target.execute(
                "SELECT rowid FROM %s WHERE %s MATCH ? LIMIT 50" % (table, table),
                (match,),
            ).fetchall()
            print(
                "hybrid-query",
                label,
                "table=%s" % table,
                "seconds=%.4f" % (time.perf_counter() - started),
                "rows=%d" % len(rows),
            )
        target.close()
        target = None
        print("hybrid-clone-mb=%.1f" % (clone.stat().st_size / 1048576))
    finally:
        if source is not None:
            source.close()
        if target is not None:
            target.close()
        shutil.rmtree(temporary, ignore_errors=True)


def measure_import(database: Path, source: Path, drop_file_indexes: bool = False) -> None:
    temporary = Path(tempfile.mkdtemp(prefix="ltfs-import-benchmark-"))
    clone = temporary / "catalog.db"
    source_connection = _connect_read_only(database)
    target_connection = sqlite3.connect(str(clone))
    try:
        started = time.perf_counter()
        source_connection.backup(target_connection)
        target_connection.close()
        target_connection = None
        source_connection.close()
        source_connection = None
        print("import-backup seconds=%.3f" % (time.perf_counter() - started))

        if drop_file_indexes:
            connection = sqlite3.connect(str(clone))
            try:
                names = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' "
                    "AND tbl_name='files' AND name NOT LIKE 'sqlite_autoindex_%'"
                ).fetchall()
                for (name,) in names:
                    connection.execute('DROP INDEX "%s"' % name.replace('"', '""'))
                connection.commit()
                print("dropped-file-indexes", len(names))
            finally:
                connection.close()

        config = AppConfig(
            project_root=temporary,
            source_path=temporary,
            database_path=clone,
            host="127.0.0.1",
            port=27888,
            log_path=temporary / "benchmark.log",
            log_level="INFO",
            batch_size=10000,
            stability_checks=1,
            stability_delay_seconds=0,
            startup_scan=False,
        )
        engine = create_engine_for_config(config)
        started = time.perf_counter()
        result = import_schema(engine, source, config, source.with_suffix(".cm"), force=True)
        print(
            "import seconds=%.3f status=%s files=%d dirs=%d"
            % (time.perf_counter() - started, result.status, result.file_count, result.directory_count)
        )
        engine.dispose()
        print("import-clone-mb=%.1f" % (clone.stat().st_size / 1048576))
    finally:
        if source_connection is not None:
            source_connection.close()
        if target_connection is not None:
            target_connection.close()
        shutil.rmtree(temporary, ignore_errors=True)


def measure_btree_indexes(path: Path) -> None:
    temporary = Path(tempfile.mkdtemp(prefix="ltfs-index-benchmark-"))
    clone = temporary / "catalog.db"
    source = _connect_read_only(path)
    target = sqlite3.connect(str(clone))
    try:
        started = time.perf_counter()
        source.backup(target)
        source.close()
        source = None
        target.close()
        target = None
        print("index-backup seconds=%.3f" % (time.perf_counter() - started))

        config = AppConfig(
            project_root=temporary,
            source_path=temporary,
            database_path=clone,
            host="127.0.0.1",
            port=27888,
            log_path=temporary / "benchmark.log",
            log_level="INFO",
            batch_size=10000,
            stability_checks=1,
            stability_delay_seconds=0,
            startup_scan=False,
        )
        engine = create_engine_for_config(config)
        started = time.perf_counter()
        initialize_database(engine)
        engine.dispose()
        print("index-build seconds=%.3f" % (time.perf_counter() - started))

        connection = sqlite3.connect(str(clone))
        try:
            queries = (
                (
                    "recent",
                    "SELECT id FROM files WHERE is_directory = 0 "
                    "ORDER BY modified_at DESC, id DESC LIMIT 50",
                    (),
                ),
                (
                    "browse",
                    "SELECT id FROM files WHERE tape_id = ? AND parent_path = ? "
                    "ORDER BY is_directory DESC, name, id LIMIT 50",
                    (25, ""),
                ),
                (
                    "events",
                    "SELECT id FROM ingest_events ORDER BY started_at DESC, id DESC LIMIT 50",
                    (),
                ),
            )
            for label, sql, parameters in queries:
                plan = connection.execute("EXPLAIN QUERY PLAN " + sql, parameters).fetchall()
                started = time.perf_counter()
                rows = connection.execute(sql, parameters).fetchall()
                print(
                    "indexed-query",
                    label,
                    "seconds=%.4f" % (time.perf_counter() - started),
                    "rows=%d" % len(rows),
                    "plan=%s" % plan,
                )
        finally:
            connection.close()
        print("index-clone-mb=%.1f" % (clone.stat().st_size / 1048576))
    finally:
        if source is not None:
            source.close()
        if target is not None:
            target.close()
        shutil.rmtree(temporary, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=Path("data/ltfs.db"))
    parser.add_argument("--fts", action="store_true")
    parser.add_argument("--compact-fts", action="store_true")
    parser.add_argument("--hybrid-search", action="store_true")
    parser.add_argument("--import-source", type=Path)
    parser.add_argument("--drop-file-indexes", action="store_true")
    parser.add_argument("--indexes", action="store_true")
    args = parser.parse_args()
    measure_current_database(args.database)
    if args.fts:
        measure_fts(args.database)
    if args.compact_fts:
        measure_compact_fts(args.database)
    if args.hybrid_search:
        measure_hybrid_search_index(args.database)
    if args.import_source:
        measure_import(args.database, args.import_source, args.drop_file_indexes)
    if args.indexes:
        measure_btree_indexes(args.database)


if __name__ == "__main__":
    main()
