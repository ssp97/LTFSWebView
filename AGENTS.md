# Repository Guidance

- The repository now contains a Python backend, parser/import tests, and a Vue/Vite frontend MVP. Backend and frontend commands listed below are verified in this workspace.
- The intended application is a Windows-only LAN service for indexing `C:\App\LTFSCopyGUI\schema`; do not assume an existing app, package manager, or framework when bootstrapping it.
- Real LTFSCopyGUI `.schema` files are UTF-8 XML LTFS Index documents (`<ltfsindex version="2.4.0">`), not JSON; the root `<directory><name>` is the tape barcode and nested `<directory>`/`<file>` nodes form the full index.
- Matching `.cm` files are text media reports, not file indexes; use them as optional sources for barcode, LTO generation, partition capacity, and media statistics.
- The external source has been observed to contain 167 `.schema` files totaling about 4.49 GB, with individual files up to about 439 MB; parse XML with streaming APIs such as `iterparse`, avoid loading a whole document or all files into memory, and batch database writes.
- Treat each valid XML index as a snapshot identified by its tape, generation, and update time; parse and validate completely before a single database transaction, and retain the previous valid snapshot if parsing or import fails.
- Preserve Unicode and long nested paths from LTFS indexes, including Chinese names; do not normalize away path components or assume ASCII filenames.
- Do not modify or copy the external `C:\App\LTFSCopyGUI` installation as part of repository work; use small representative samples for tests and keep large real indexes out of Git.
- When adding build or test tooling, update this file with the exact verified commands and any required command order; do not document guessed commands.

## Implementation Status (IMPLEMENTATION_PLAN.md archived 2026-08-20)

`IMPLEMENTATION_PLAN.md` (707 lines, 7 phases + 14 completion criteria) is now considered fully implemented and has been deleted (2026-08-20). Key normative constraints retained here for future guardrails:

- MVP scope: Windows-only LAN unauthenticated Web service — `.schema` LTFS XML → SQLite → search / tape & capacity / browse / ingest health. Explicitly out-of-scope: tape writing/restoring, LTFS mounting, drive control, remote LTFSCopyGUI execution.
- Stack (unchanged): Python 3.12+ FastAPI/Uvicorn/SQLAlchemy 2.x/SQLite/Pydantic v2/watchdog/psutil/pytest; TypeScript Vue3/Vite/Element Plus/Vue Router; single Python process, single port `27888`, single SQLite DB, FastAPI serves `/api/*` + `frontend/dist`. No Pinia/Redis/Celery/Postgres/Docker/WebSocket in MVP.
- Architecture: `schema/.cm → scanner → LTFS XML+CM parser → ParsedTape/ParsedFile → staging → single SQLite transaction → FastAPI → Vue`; ingest queue single writer: `startup / manual / watchdog / periodic scan → deduped queue → single ingest worker`; watchdog must only enqueue (2s debounce, repeat size/mtime stability), never parse or DB-write in callback.
- Data invariants: tape identity prefers `volume_uuid` else `barcode` (`backend/app/services/importer.py:213`); snapshot ordering `generation desc, update_time desc, source_mtime desc`, stale never replaces active (`importer.py:395`); fingerprint = `path+size+mtime_ns` (no hashing of 4.49 GB); capacity precedence `media_report(.cm) > user override > schema-derived > sum(length) > LTO default`; LTFS paths use `/`, preserve Unicode/long paths (`ltfs_xml_parser.py:91`); `UNIQUE(tape_id, path)` etc. (`models.py:60`); deletes only inside successful snapshot-replace transaction; failed import retains previous snapshot + `ingest_events.status=failed`.
- API contract: paginated + SQL-filtered (no Python full fetch), `default 50 / max 200` (`routes.py:27`), `ORDER BY ... id` tie-breaker (`routes.py:131`); endpoints `GET /api/status, /api/dashboard, /api/tapes, /api/tapes/{id}, /api/tapes/{id}/files, /api/files/search, /api/files/recent, /api/ingest (+ /ingest/state), POST /api/ingest/scan, GET/PUT /api/settings` plus extensions `POST /api/tapes/import, PUT/DELETE /api/tapes/{id}, POST /api/ingest/clear-schemas`.
- Frontend order (done): Dashboard → Search → Tape detail → Tape list → Ingest → Settings; 6 Vue views under `frontend/src/views/` + `router/index.ts:9`; dense storage-management layout with loading/empty/error states.
- Deferred (do not add): auth/users/permissions, tape write/restore, drive control, LTFS mount, remote LTFSCopyGUI, complex scheduler, WebSocket, Redis/Celery, Postgres/Docker, cloud sync, public internet.
- Completion 14/14 verified: service starts, SQLite auto-init, real XML import (BK0026L5 13,774 files / 439 MB max), Unicode nested browse/search, capacity with source, search→barcode, detail→browse, non-blocking scan, auto-detect, failed→retain, `psutil` process state (`routes.py:218`), 31 pytest pass, frontend build, README verified commands.

## Verified Commands

Run from `C:\App\LTFSWebView`:

```text
python -m compileall -q backend
python -m pytest backend/tests -q
git diff --check
```

The backend test suite currently passes with 31 tests. It covers sanitized parser fixtures, transactional import behavior, scan behavior, watcher debounce behavior, settings persistence, empty-barcode fallback, paginated API responses, browser schema upload, tape metadata editing, user metadata preservation during reimport, tape deletion, clearing source schema files, FTS fallback to LIKE when the derived index is absent, and LTO capacity estimation (LTFS partitioned vs native max, 10 generations).

Backend startup (`backend/app/main.py:34`) calls `initialize_database` which incrementally creates the B-Tree indexes `ix_files_tape_browse`, `ix_files_recent_file`, `ix_ingest_events_recent`, `ix_media_reports_latest`, `ix_tape_snapshots_source_file` (`backend/app/db/models.py:60`, `backend/app/db/session.py:38`). Production migration verified on `data/ltfs.db` (1,622,602 files):

```text
# B-Tree indexes (one-time, online)
python -c "from pathlib import Path; from backend.app.config import AppConfig; from backend.app.db.session import create_engine_for_config, initialize_database; c=AppConfig.load(); e=create_engine_for_config(c); initialize_database(e)"
# -> 26.6s, 1565.2 -> 1841.0 MB, recent 0.0018s / browse 0.0002s / events 0.0001s

# FTS derived index (one-time full rebuild, then per-tape incremental on import)
python -c "import pathlib, sqlite3; from backend.app.services.search_index import rebuild_search_index; db=pathlib.Path('data/ltfs.db'); con=sqlite3.connect(str(db)); con.execute('PRAGMA busy_timeout=30000'); rebuild_search_index(con)"
# -> 194.34s, 1841.0 -> 2048.4 MB, file_search 1622602 / file_search_short 533056, LIKE 3.2s -> FTS 0.0013s
```

Per-tape incremental rebuild is done automatically by `backend/app/services/importer.py:274` (`_rebuild_tape_search_index_best_effort`) and `backend/app/services/catalog.py:12` on delete; no manual command needed for normal imports.

From `C:\App\LTFSWebView\frontend`, after Node.js LTS is installed with `scoop install nodejs-lts`:

```text
npm install
npm run build
```

The frontend production build is verified. `npm run dev` is defined for local development but has not been kept running as part of verification.

On this Windows workspace, Scoop is installed at `C:\App\scoop`. OpenCode terminal sessions can retain an older inherited `PATH` even after Node.js LTS is installed, causing `node` and `npm` to appear unavailable. If either command is not found, refresh the current PowerShell session before running the frontend commands:

```powershell
$nodeRoot = scoop prefix nodejs-lts
$env:Path = "$nodeRoot;$nodeRoot\bin;C:\App\scoop\shims;$env:Path"
node --version
npm --version
```

The required order is PATH refresh, `node --version`, `npm --version`, then `npm install` or `npm run build` from `frontend`. The verified installation currently reports Node.js `v24.19.0` and npm `11.17.0`.

The following real-source checks were also run read-only against the external installation:

```text
XM0001L5 schema: 4 files, 0 nested directories
BK0026L5 schema: 13,774 files, 472 nested directories
BK0026L5 end-to-end import: successful, approximately 2.39 seconds
```

Packaging (Windows exe) verified in this workspace with PyInstaller 6.12.0 and Node.js v24.19.0:

```text
# 1. Frontend must be built first (produces frontend/dist)
npm run build
# from frontend/, or via helper which runs it automatically
python build_exe.py --frontend

# 2. One-file exe (default) - bundles backend + frontend/dist + config.yaml
python -m PyInstaller --noconfirm --clean LTFSWebView.spec
# helper equivalent:
python build_exe.py
build.bat

# Output
dist/LTFSWebView.exe

# 3. Run the exe (portable, config/data/logs alongside exe)
dist/LTFSWebView.exe
# -> http://localhost:27888 , http://<lan-ip>:27888
# Ctrl+C to stop
```

Notes:

- `backend/app/config.py:11` detects `sys.frozen` / `sys._MEIPASS` and uses the exe directory (`sys.executable` parent) for `data/ltfs.db`, `logs/app.log`, and `config.yaml`; the bundled `frontend/dist` is resolved via `BUNDLE_ROOT` / `_MEIPASS` in `backend/app/main.py:25`.
- `LTFSWebView.spec:1` is the single spec; `build_exe.py:1` and `build.bat:1` are thin wrappers that ensure `frontend/dist` exists before invoking PyInstaller. Do not commit `build/` or `dist/` (`/.gitignore:14`).
- The exe is `console=True` (logs to console and `logs/app.log`); `onefile` unpacks to a temp dir on each launch.

## Performance & Indexing Notes (condensed 2026-08-19 -- full OPTIMIZATION_STATUS.md removed, see git history)

- Scale & bottleneck: production `data/ltfs.db` ~1.62M files (46 tapes, 79 snapshots); largest tape CB0218L5 390,540 files / 439 MB (`LTFSIndex_Load_CB0218L5_20250314_003514.1303128.schema`). Bottleneck split ~34-40s parse + 25-30s DB replace; streaming `iterparse` + batched writes mandatory, do not load whole XML or all files into memory.
- B-Tree indexes (low-risk, online incremental via `initialize_database` `backend/app/db/session.py:38` + `backend/app/db/models.py:60`): `ix_files_tape_browse(tape_id,parent_path,is_directory,name,id)` browse covering index, `ix_files_recent_file(modified_at,id) WHERE is_directory=0` recent, `ix_ingest_events_recent(started_at,id)`, `ix_media_reports_latest(tape_id,parsed_at,id)`, `ix_tape_snapshots_source_file(source_file)` -- recent/browse/events from seconds -> 0.0001-0.0018s.
- FTS5 derived index -- dual contentless `detail=none` tables (`backend/app/services/search_index.py:1`): `file_search(search_text, tokenize='trigram')` for substrings >=3 (`search_text=name||' '||path`, query `"abc" AND "bcd"` via `_trigram_query`), `file_search_short(tokens, tokenize='unicode61')` for CJK bigrams (`报告`->`bg62a5544a` via `_cjk_bigrams`). Full rebuild `rebuild_search_index` offline only (~194s, +207 MB on 1.62M files, LIKE 3.2s->FTS 0.0013s); per-tape incremental `rebuild_tape_search_index`/`delete_tape_search_index` runs automatically on import (`backend/app/services/importer.py:274` best-effort, `PRAGMA busy_timeout=30000`) and delete (`backend/app/services/catalog.py:12`), no manual step needed. API `backend/app/api/routes.py:336` tries FTS `MATCH` then falls back to `LIKE` if table missing/error.
- FTS5 constraints verified on this DB: `detail=none` trigram does not support phrase `MATCH '"phrase"'` (`fts5: phrase queries are not supported`), must use trigram `AND`; `DELETE ... WHERE rowid IN (SELECT...)` fails on contentless (`cannot DELETE from contentless fts5 table`), prune via `EXCEPT` + `rowid=?` loop (`search_index.py:119`).
- Import path (`backend/app/services/importer.py:175`): staging single transaction `BEGIN->executemany->COMMIT` + `ATTACH DATABASE` + `INSERT ... SELECT` to avoid per-row Python `dict`/`datetime` conversion; `config.batch_size` 10000; `parse_times=False` (`backend/app/parsers/models.py:10`) skips `datetime.fromisoformat`, time strings normalized via substring truncation (`ltfs_xml_parser.py:73`). BK0026L5 (13,774 files) 2.40s->1.78s.
- Parser: `lxml` strict `recover=False` + `error_log` check preferred (~10-15% gain on 439 MB: ~35s vs ~40s `ElementTree`), fallback to stdlib `ElementTree` if absent (`backend/app/parsers/ltfs_lxml_parser.py:1`, `ltfs_xml_parser.py:8`); dependency `lxml>=6.0,<7` (`backend/requirements.txt:10`).
- Stability: `PRAGMA busy_timeout=30000` (`backend/app/db/session.py:32`), all paginated `ORDER BY` include `id` tie-breaker (`backend/app/api/routes.py:131`) to avoid jitter.
- Operational: always test new indexes on a clone first (B-Tree +276 MB, FTS +207 MB); monitor WAL growth on >400 MB imports and `checkpoint`; do not run `VACUUM`/`synchronous=OFF` on request path -- maintenance window only. Offline benchmarks: `python -m backend.benchmarks.performance --indexes/--compact-fts/--import-source <schema>` (full FTS 2-4 min, per-tape ~15-20s for 390k files).
