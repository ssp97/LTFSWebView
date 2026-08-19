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

## Verified Commands

Run from `C:\App\LTFSWebView`:

```text
python -m compileall -q backend
python -m pytest backend/tests -q
git diff --check
```

The backend test suite currently passes with 20 tests. It covers sanitized parser fixtures, transactional import behavior, scan behavior, watcher debounce behavior, settings persistence, empty-barcode fallback, paginated API responses, browser schema upload, tape metadata editing, user metadata preservation during reimport, tape deletion, clearing source schema files, and FTS fallback to LIKE when the derived index is absent.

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
