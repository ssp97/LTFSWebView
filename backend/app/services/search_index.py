"""Rebuildable SQLite search index for the active file catalog.

Two contentless FTS5 tables:
- ``file_search``: trigram index over ``name + ' ' + path`` for substring search >=3 chars
- ``file_search_short``: bigram ``bgXXXX`` tokens for CJK 2-char queries

Both tables are ``content='' , detail=none`` so they are rebuildable and do not
add triggers to ``files``.  Imports keep the hot path fast and rebuild only the
affected tape segment.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Iterable, Iterator, Optional

logger = logging.getLogger(__name__)

SEARCH_TABLE = "file_search"
SHORT_SEARCH_TABLE = "file_search_short"


def _is_cjk(character: str) -> bool:
    codepoint = ord(character)
    return (
        0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
    )


def _cjk_bigrams(value: str) -> Iterator[str]:
    normalized = value.casefold()
    for index in range(len(normalized) - 1):
        gram = normalized[index : index + 2]
        if _is_cjk(gram[0]) and _is_cjk(gram[1]):
            # Keep the token as one unicode61 term for detail=none queries.
            yield "bg%04x%04x" % (ord(gram[0]), ord(gram[1]))


def _trigram_query(value: str) -> str:
    normalized = value.casefold()
    grams = {normalized[index : index + 3] for index in range(len(normalized) - 2)}
    return " AND ".join('"%s"' % gram.replace('"', '""') for gram in sorted(grams))


def _short_query(value: str) -> Optional[str]:
    grams = list(dict.fromkeys(_cjk_bigrams(value)))
    if len(value) == 2 and len(grams) == 1:
        return grams[0]
    return None


def _table_sql(connection: sqlite3.Connection, name: str) -> Optional[str]:
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row[0] if row else None


def _ensure_tables(connection: sqlite3.Connection) -> None:
    """Create search tables if missing or with the expected new schema."""
    # file_search: contentless trigram, single column search_text
    sql = _table_sql(connection, SEARCH_TABLE)
    expected_fragment = "search_text"
    if sql is not None and (expected_fragment not in sql or "content='files'" in sql):
        logger.info("migrating %s to contentless trigram (was %r)", SEARCH_TABLE, sql)
        connection.execute(f"DROP TABLE IF EXISTS {SEARCH_TABLE}")

    sql_short = _table_sql(connection, SHORT_SEARCH_TABLE)
    if sql_short is not None and "tokens" not in sql_short:
        connection.execute(f"DROP TABLE IF EXISTS {SHORT_SEARCH_TABLE}")

    connection.execute(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS {SEARCH_TABLE} USING fts5("
        "search_text, content='', detail=none, tokenize='trigram')"
    )
    connection.execute(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS {SHORT_SEARCH_TABLE} USING fts5("
        "tokens, content='', detail=none, tokenize='unicode61')"
    )


def _short_rows(connection: sqlite3.Connection, tape_id: Optional[int] = None) -> Iterable[tuple]:
    """Yield (rowid, tokens) for files that contain at least one CJK bigram."""
    if tape_id is None:
        cursor = connection.execute("SELECT id, name, path FROM files")
    else:
        cursor = connection.execute(
            "SELECT id, name, path FROM files WHERE tape_id=?", (tape_id,)
        )
    for file_id, name, path in cursor:
        tokens = set(_cjk_bigrams(name or ""))
        tokens.update(_cjk_bigrams(path or ""))
        if not tokens:
            continue
        yield (file_id, " ".join(sorted(tokens)))


def rebuild_search_index(connection: sqlite3.Connection) -> None:
    """Full rebuild – disposable, rebuildable (used by benchmarks / admin)."""

    connection.execute(f"DROP TABLE IF EXISTS {SEARCH_TABLE}")
    connection.execute(f"DROP TABLE IF EXISTS {SHORT_SEARCH_TABLE}")
    _ensure_tables(connection)
    # trigram – bulk insert via SELECT (contentless, so no rebuild trigger)
    connection.execute(
        f"INSERT INTO {SEARCH_TABLE}(rowid, search_text) "
        "SELECT id, coalesce(name,'') || ' ' || coalesce(path,'') FROM files"
    )
    connection.executemany(
        f"INSERT INTO {SHORT_SEARCH_TABLE}(rowid, tokens) VALUES (?, ?)",
        _short_rows(connection),
    )
    connection.commit()


def _prune_orphans(connection: sqlite3.Connection, limit_check: bool = True) -> None:
    """Remove FTS rows whose rowid no longer exists in ``files``.

    Contentless FTS5 tables do not support ``DELETE ... WHERE rowid IN
    (SELECT ...)`` or ``NOT IN`` efficiently.  We therefore fall back to a
    per-row delete when the fast path raises ``OperationalError``.
    """

    if limit_check:
        # Quick check: if the counts match and a probe finds no orphan, skip.
        try:
            fts_cnt = connection.execute(f"SELECT COUNT(*) FROM {SEARCH_TABLE}").fetchone()[0]
            files_cnt = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            if fts_cnt == files_cnt:
                # Probe for any orphan without scanning all rows
                probe = connection.execute(
                    f"SELECT 1 FROM {SEARCH_TABLE} WHERE rowid NOT IN (SELECT id FROM files) LIMIT 1"
                ).fetchone()
                if probe is None:
                    # Also check short table
                    probe2 = connection.execute(
                        f"SELECT 1 FROM {SHORT_SEARCH_TABLE} WHERE rowid NOT IN (SELECT id FROM files) LIMIT 1"
                    ).fetchone()
                    if probe2 is None:
                        return
        except sqlite3.OperationalError:
            pass

    for table in (SEARCH_TABLE, SHORT_SEARCH_TABLE):
        # Fast path – works for non-contentless tables; for contentless it
        # raises "cannot DELETE from contentless fts5 table".
        try:
            connection.execute(f"DELETE FROM {table} WHERE rowid NOT IN (SELECT id FROM files)")
            continue
        except sqlite3.OperationalError:
            pass
        # Fallback: collect orphan rowids via EXCEPT and delete one-by-one.
        # This scans the FTS table once – acceptable for the incremental
        # rebuild path (tens to hundreds of thousands of rows at most).
        try:
            orphans = [
                row[0]
                for row in connection.execute(f"SELECT rowid FROM {table} EXCEPT SELECT id FROM files")
            ]
        except sqlite3.OperationalError:
            # If even the SELECT is not supported, skip pruning – stale rows
            # will be cleaned on the next full rebuild.
            continue
        for rowid in orphans:
            try:
                connection.execute(f"DELETE FROM {table} WHERE rowid=?", (rowid,))
            except sqlite3.OperationalError:
                break


def rebuild_tape_search_index(
    connection: sqlite3.Connection, tape_id: int, old_rowids: list[int] | None = None
) -> None:
    """Rebuild only the segment for ``tape_id`` – fast path for import.

    ``old_rowids`` are the file ids that were deleted from ``files`` for
    this tape before the new snapshot was inserted.  When provided we can
    delete exactly those orphan FTS rows without scanning the entire index.
    """

    _ensure_tables(connection)

    # Remove any existing FTS rows for the current snapshot of this tape
    # (needed when rebuilding a tape that was already indexed, e.g. after a
    # full rebuild).  Contentless tables only support ``DELETE WHERE rowid=?``.
    try:
        cur_ids = [row[0] for row in connection.execute("SELECT id FROM files WHERE tape_id=?", (tape_id,))]
    except sqlite3.OperationalError:
        cur_ids = []
    for rowid in cur_ids:
        for table in (SEARCH_TABLE, SHORT_SEARCH_TABLE):
            try:
                connection.execute(f"DELETE FROM {table} WHERE rowid=?", (rowid,))
            except sqlite3.OperationalError:
                pass

    # Remove orphan rows left from the previous snapshot.  If the caller
    # supplied the exact old ids we delete those directly (fast).  Otherwise
    # fall back to a global prune.
    if old_rowids:
        for rowid in old_rowids:
            for table in (SEARCH_TABLE, SHORT_SEARCH_TABLE):
                try:
                    connection.execute(f"DELETE FROM {table} WHERE rowid=?", (rowid,))
                except sqlite3.OperationalError:
                    pass
    else:
        _prune_orphans(connection)

    # Insert new rows for this tape
    connection.execute(
        f"INSERT INTO {SEARCH_TABLE}(rowid, search_text) "
        "SELECT id, coalesce(name,'') || ' ' || coalesce(path,'') FROM files WHERE tape_id=?",
        (tape_id,),
    )
    connection.executemany(
        f"INSERT INTO {SHORT_SEARCH_TABLE}(rowid, tokens) VALUES (?, ?)",
        _short_rows(connection, tape_id=tape_id),
    )
    connection.commit()


def delete_tape_search_index(connection: sqlite3.Connection, tape_id: int) -> None:
    """Remove all index rows for a deleted tape (rowids already gone from files)."""

    # ``tape_id`` is already gone from ``files`` (catalog.delete_tape deletes
    # the files first), so the corresponding FTS rows are now orphans.
    _prune_orphans(connection)
    connection.commit()


def is_search_index_available(connection: sqlite3.Connection) -> bool:
    """Return True if both FTS tables exist and are queryable."""

    for table in (SEARCH_TABLE, SHORT_SEARCH_TABLE):
        if _table_sql(connection, table) is None:
            return False
    return True


def search_match(value: str) -> tuple[str, str]:
    """Return the FTS table and MATCH expression for a supported query."""

    short_query = _short_query(value)
    if short_query is not None:
        return SHORT_SEARCH_TABLE, short_query
    if len(value.casefold()) >= 3:
        return SEARCH_TABLE, _trigram_query(value)
    raise ValueError("search term must contain at least three characters or two CJK characters")
