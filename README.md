<div align="center">

# LTFS WebView

**Offline LTO Tape Index Search & LAN Web Catalog for LTFSCopyGUI**

Search millions of archived files in milliseconds, browse directory trees, and track LTO capacity across your tape library — without mounting physical tapes.

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue 3](https://img.shields.io/badge/Vue-3.5-4FC08D?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html)
[![Platform](https://img.shields.io/badge/Platform-Windows%20LAN-0078D6?logo=windows&logoColor=white)](#quick-start)

**English** | [简体中文](README.zh-CN.md)

[Features](#features) · [Screenshots](#screenshots) · [Quick Start](#quick-start) · [Search Syntax](#search-syntax) · [Architecture & Performance](#architecture--performance) · [Packaging](#packaging-windows-exe)

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/dashboard-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/dashboard-light.png" />
  <img src="docs/screenshots/dashboard-light.png" alt="LTFS WebView Dashboard" width="92%" />
</picture>

</div>

---

## Overview

**LTFS WebView** is a lightweight Windows LAN web service designed to parse and index LTFS XML snapshots (`.schema`) and media reports (`.cm`) produced by **LTFSCopyGUI**.

It aggregates offline tape directories into a single SQLite database with Everything-like instant search, directory browsing, capacity tracking, and automatic change detection — while maintaining a strict **read-only safety boundary**: it never modifies the `LTFSCopyGUI` source directory and performs no tape writing, mounting, or drive control.

---

## Features

- **Streaming Large-XML Parsing**: Uses `lxml` / `iterparse` to stream LTFS 2.4.0 XML indexes and `.cm` media reports, tested on 400 MB+ single snapshots while preserving full Unicode and deeply nested CJK paths.
- **Millisecond Full-Text Search**: Dual derived SQLite FTS5 tables (`trigram` for substrings + CJK `bigram` for 2-character queries) deliver ~1.3 ms queries across 1.6M+ files, with Everything-like query syntax and match highlighting.
- **Auto-Watch & Atomic Snapshots**: Built-in `watchdog` debounced folder monitoring, periodic scans, and browser-based `.schema` uploads. Snapshots replace atomically in a single SQLite transaction; failed imports preserve the previous valid snapshot.
- **Multi-Source LTO Capacity Tracking**: Automatically resolves capacity with precedence `media report (.cm) > user override > schema-derived > file sum > LTO 1–10 capacity estimation`.
- **Modern Web UI**: Built with Vue 3 + TypeScript, featuring **Light / Dark themes**, **English / Simplified Chinese i18n**, and editable tape aliases, LTO generations, and notes (preserved across snapshot re-imports).
- **Single-Process, Zero External Services**: FastAPI serves both `/api/*` and the bundled Vue frontend from a single port (`27888`) backed by one SQLite file — and can be packaged into a standalone portable `LTFSWebView.exe`.

---

## Screenshots

### Dashboard (Light & Dark Themes)

| Light Mode | Dark Mode |
| :---: | :---: |
| ![Dashboard Light](docs/screenshots/dashboard-light.png) | ![Dashboard Dark](docs/screenshots/dashboard-dark.png) |

### Full-Text Search (Everything-Style Query & Highlighting)

![File Search](docs/screenshots/search.png)

### Tape Catalog & Offline Directory Browser

| Tape Catalog & Capacity Overview | Tape Detail & Directory Tree |
| :---: | :---: |
| ![Tape Catalog](docs/screenshots/tapes.png) | ![Tape Detail](docs/screenshots/tape-detail.png) |

---

## Quick Start

### Option 1: Portable Windows EXE (Recommended)

Run the packaged `LTFSWebView.exe` directly — no Python or Node.js required on the target machine:

```powershell
.\LTFSWebView.exe
```

Once running, open:
- Local: `http://localhost:27888`
- LAN: `http://<your-lan-ip>:27888`
- Health check: `http://localhost:27888/api/health`

Runtime files are stored alongside the executable:
- `config.yaml` (configuration; bundled defaults are used if absent)
- `data/ltfs.db` (SQLite catalog database)
- `logs/app.log` (application logs)

### Option 2: Run from Source

**Prerequisites**: Python 3.12+ and Node.js LTS (for building or developing the frontend)

```powershell
# 1. Clone the repository
git clone https://github.com/ssp97/LTFSWebView.git
cd LTFSWebView

# 2. Install backend dependencies
pip install -r backend/requirements.txt

# 3. Build the frontend (outputs frontend/dist, served automatically by FastAPI)
cd frontend
npm install
npm run build
cd ..

# 4. Start the service (listens on 0.0.0.0:27888 by default)
python backend/run.py
```

For frontend hot-reload development:

```powershell
# Terminal 1: start FastAPI backend
python backend/run.py

# Terminal 2: start Vite dev server (proxies /api -> localhost:27888)
cd frontend
npm run dev
```

### Running Tests

```powershell
python -m pytest backend/tests -q
```

---

## Search Syntax

The File Search view supports live debounced search, tape/type/extension filters, and **Everything-like** free-text syntax:

| Example | Description |
| :--- | :--- |
| `4K ProRes` | Space-separated terms (AND match across filename and full path) |
| `"2025 Documentary"` | Quoted phrase kept contiguous |
| `ext:mp4;mov;mkv` | Filter by extensions separated by `;`, `,`, or `\|` |
| `path:2025_Archive` | Filter by directory path prefix (aliases: `parent:`, `infolder:`, `p:`) |
| `Deliverables_Master/` | Trailing `/` or `\` matches as a folder prefix |
| `4K ext:mp4 path:2025` | Combine any filters freely |

---

## Configuration

The service loads `config.yaml` from the repository root (or alongside `LTFSWebView.exe`). Most runtime settings can also be updated live from the **Settings** page:

```yaml
source:
  path: 'C:\App\LTFSCopyGUI\schema'   # LTFSCopyGUI schema directory (read-only)

database:
  path: data/ltfs.db

service:
  host: 0.0.0.0
  port: 27888

logging:
  path: logs/app.log
  level: INFO

search:
  slow_log_threshold_ms: 800           # Log warning for queries slower than this (ms)

scan:
  batch_size: 1000
  stability_checks: 2                  # Repeat size/mtime checks before importing
  stability_delay_seconds: 1.0
  startup_scan: false

watch:
  enabled: true                        # Auto-detect new/updated .schema files
  debounce_seconds: 2.0
  periodic_scan_seconds: 300.0
```

---

## Packaging (Windows EXE)

Build a single portable Windows executable (~30–60 MB) bundling both the Python service and `frontend/dist`:

```powershell
# Option A: helper script (ensures frontend/dist, then runs PyInstaller)
python build_exe.py
# Force a fresh frontend build:
python build_exe.py --frontend

# Option B: batch script
.\build.bat

# Option C: manual steps
cd frontend && npm run build && cd ..
python -m PyInstaller --noconfirm --clean LTFSWebView.spec
```

The executable is written to `dist/LTFSWebView.exe`. For a folder-based distribution (`onedir`), see `python build_exe.py --onedir` and `LTFSWebView.spec`.

---

## Architecture & Performance

### Data Flow

```mermaid
flowchart LR
    A[".schema / .cm Source<br/>(Read-Only)"] --> B["Watcher / Scanner<br/>Deduped Queue"]
    B --> C["Streaming Parser<br/>lxml / iterparse"]
    C --> D["Staging + Atomic Swap<br/>SQLite WAL"]
    D --> E["Covering B-Tree<br/>+ Dual FTS5 Indexes"]
    E --> F["FastAPI REST API<br/>:27888"]
    F --> G["Vue 3 + TypeScript<br/>Web UI"]
```

### Verified Benchmarks

Measured on a real production archive (167 `.schema` files, ~4.49 GB total, largest single XML 439 MB, **1,622,602 indexed files**):

| Workload | Measured Latency | Implementation |
| :--- | :--- | :--- |
| Full-text search | **~1.3 ms** (vs. 3.2 s `LIKE`) | Dual contentless FTS5 (`trigram` + CJK `bigram`), automatic `LIKE` fallback |
| Directory browse | **~0.2 ms** | Covering B-Tree index `ix_files_tape_browse` |
| Recent files query | **~1.8 ms** | Partial index `ix_files_recent_file` |
| Ingest history query | **~0.1 ms** | Index `ix_ingest_events_recent` |
| Medium tape import (13,774 files) | **~1.8 s** | Streaming XML parse + Staging `ATTACH` bulk insert + incremental FTS update |

> [!NOTE]
> **Scope & Safety**: LTFS WebView is designed as an unauthenticated, read-only LAN catalog service. It intentionally excludes tape writing/restoring, LTFS mounting, drive control, and remote LTFSCopyGUI execution. Run it only on trusted local or LAN networks.

---

## API Overview

<details>
<summary>Click to expand REST API endpoints (SQL-paginated, default 50 / max 200 items)</summary>

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service and database health check |
| `GET` | `/api/status` | Source path status, tape/file counts, and LTFSCopyGUI process state |
| `GET` | `/api/dashboard` | Aggregated dashboard metrics, tape summary, recent ingests & files |
| `GET` | `/api/tapes` | Paginated tape list with optional search filter |
| `POST` | `/api/tapes/import` | Upload and import a `.schema` file from the browser |
| `GET` | `/api/tapes/{id}` | Tape detail, active snapshot, and media report metadata |
| `PUT` | `/api/tapes/{id}` | Update custom tape name, LTO generation, capacity override, and notes |
| `DELETE` | `/api/tapes/{id}` | Delete a tape and its associated index records |
| `GET` | `/api/tapes/{id}/files` | Browse files and subdirectories under a given `parent_path` |
| `GET` | `/api/files/search` | Full-text search with Everything-like syntax and filters |
| `GET` | `/api/files/recent` | List recently modified files |
| `GET` | `/api/ingest` | Paginated ingest event history |
| `GET` | `/api/ingest/state` | Live background scan/import worker progress |
| `POST` | `/api/ingest/scan` | Trigger a non-blocking source directory scan |
| `POST` | `/api/ingest/clear-schemas` | Explicitly remove already-imported source schema files |
| `GET` / `PUT` | `/api/settings` | Read or update persisted runtime settings |

</details>

---

## Related Projects

- [LTFSCopyGUI](https://github.com/LCG-Dev-Group/LTFSCopyGUI) — Open-source LTFS tape read/write and index snapshot utility for Windows
