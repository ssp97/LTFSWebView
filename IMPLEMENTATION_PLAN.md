# LTO Tape File Manager Implementation Plan

## 1. Scope

Build a Windows-only, LAN-accessible, unauthenticated Web service that indexes LTFSCopyGUI tape metadata and lets users find files, identify their tape, inspect tape capacity, browse indexed directories, and monitor ingestion health.

The MVP priority is:

```text
Schema file -> parse -> SQLite -> search -> tape and capacity information
```

The service does not write to tapes, restore files, mount LTFS, control tape hardware, or remotely control LTFSCopyGUI.

## 2. Confirmed Source Format

The external installation is at:

```text
C:\App\LTFSCopyGUI
```

The primary data directory is:

```text
C:\App\LTFSCopyGUI\schema
```

Observed facts:

- `.schema` files are UTF-8 XML LTFS Index documents, not JSON.
- The root element is `<ltfsindex version="2.4.0">`.
- XML metadata includes creator, volume UUID, generation number, update time, partition, and start block.
- The root `<directory><name>` is the tape barcode.
- Recursive `<directory>` and `<file>` nodes contain the indexed tree.
- File nodes include name, length, timestamps, file UID, write state, extended attributes, checksum, and physical extent information.
- Chinese names, Unicode characters, long paths, and deeply nested directories occur in real data.
- Matching `.cm` files are text media reports, not file indexes.
- `.cm` reports can provide barcode, LTO format, partition sizes, capacity loss, and media statistics.
- The observed source contains about 167 `.schema` files totaling about 4.49 GB.
- Individual `.schema` files are up to about 439 MB; representative files contain thousands of files and directories.

Do not modify, move, or copy the external installation as part of repository work. Keep large real indexes out of Git and use small representative fixtures for tests.

## 3. Technology Decision

### Backend

- Python 3.12+
- FastAPI
- Uvicorn
- SQLAlchemy 2.x
- SQLite
- Pydantic v2
- watchdog
- psutil
- pytest

### Frontend

- TypeScript
- Vue 3
- Vite
- Element Plus
- Vue Router

The first version does not require Pinia, Redis, Celery, PostgreSQL, Docker, WebSocket, or a permanently running Node.js process.

### Runtime

Development:

```text
Vite       http://localhost:5173
FastAPI    http://localhost:27888
```

Production:

```text
npm run build
python backend/run.py
```

FastAPI will serve both `/api/*` and the built `frontend/dist` files. The production deployment should require one Python process, one HTTP port, and one SQLite database.

## 4. Target Architecture

```text
C:\App\LTFSCopyGUI\schema
        |
        +-- .schema: LTFS XML index
        +-- .cm: media report
        |
        v
Schema scanner
        |
        v
LTFS XML parser + CM parser
        |
        v
ParsedTape / ParsedFile
        |
        v
Staging import and validation
        |
        v
SQLite transaction
        |
        v
FastAPI
        |
        v
Vue Web UI
```

All ingestion paths share one queue and one database writer:

```text
startup scan
manual scan
watchdog callbacks
periodic scan
        |
        v
deduplicated work queue
        |
        v
single ingest worker
```

watchdog callbacks must only enqueue paths. They must not parse large XML files or write to the database.

## 5. Planned Repository Structure

```text
LTFSWebView/
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ config.py
│  │  ├─ api/
│  │  ├─ db/
│  │  ├─ parsers/
│  │  ├─ services/
│  │  └─ schemas/
│  ├─ tests/
│  ├─ requirements.txt
│  └─ run.py
├─ frontend/
│  ├─ src/
│  │  ├─ api/
│  │  ├─ components/
│  │  ├─ layouts/
│  │  ├─ router/
│  │  ├─ types/
│  │  └─ views/
│  ├─ package.json
│  └─ vite.config.ts
├─ samples/
├─ data/
├─ logs/
├─ config.yaml
├─ run.bat
├─ AGENTS.md
└─ README.md
```

No files in this structure should be created as empty placeholders. Each phase should leave a runnable and testable increment.

## 6. Data Model

### `tapes`

Stores the current valid state of one tape:

```text
id
identity_key
barcode
volume_uuid
label
generation
capacity_bytes
used_bytes
free_bytes
capacity_source
lto_generation
status
file_count
directory_count
active_snapshot_id
last_seen_at
last_indexed_at
created_at
updated_at
```

Tape identity should prefer `volume_uuid`. If it is unavailable, use the barcode. Do not assume every barcode is globally reliable or non-empty.

### `tape_snapshots`

Stores successful snapshot metadata and supports selecting the newest valid index:

```text
id
tape_id
source_file
source_size
source_mtime
volume_uuid
generation
update_time
partition
start_block
mode
status
file_count
directory_count
parsed_at
created_at
```

Snapshot ordering:

```text
generation descending
update_time descending
source mtime descending
```

An older valid snapshot must not replace a newer active snapshot.

### `files`

Stores files and directories from the active snapshot:

```text
id
tape_id
snapshot_id
path
parent_path
name
extension
size_bytes
created_at_source
modified_at
accessed_at
checksum
file_uid
is_directory
created_at
updated_at
```

Constraints and indexes:

```text
UNIQUE(tape_id, path)
INDEX(tape_id, parent_path)
INDEX(tape_id, name)
INDEX(tape_id, path)
INDEX(tape_id, extension)
INDEX(tape_id, modified_at)
INDEX(tape_id, size_bytes)
```

Use `/` for LTFS paths, not Windows path joining. Preserve all path components and Unicode characters. The root Barcode is stored as tape metadata and must not be duplicated in every file path.

### `schema_sources`

Tracks source-file change detection:

```text
id
source_file
file_size
file_mtime
fingerprint
last_seen_at
last_processed_at
last_status
last_error
```

The default fingerprint is path plus file size plus `mtime_ns`. Avoid hashing all 4.49 GB of source data on every scan.

### `media_reports`

Stores optional `.cm` metadata:

```text
id
tape_id
source_file
barcode
format
serial_number
capacity_bytes
used_bytes
free_bytes
capacity_loss_bytes
load_count
total_read_bytes
total_write_bytes
parsed_at
```

Partition details may initially be stored as structured JSON. Normalize them into a separate table only if the UI requires detailed partition browsing.

### `ingest_events`

Records every scan/import attempt:

```text
id
source_file
event_type
status
started_at
finished_at
items_added
items_updated
items_deleted
error_message
duration_ms
```

## 7. Parsing Design

Planned parser modules:

```text
backend/app/parsers/
├─ base.py
├─ models.py
├─ ltfs_xml_parser.py
└─ cm_parser.py
```

The parser layer must not import database models or repositories.

### LTFS XML parser

Use `xml.etree.ElementTree.iterparse()` or an equivalent streaming API. Do not use a whole-document parse for production-sized indexes and do not collect all file records into one Python list.

The parser should yield or batch records such as:

```python
@dataclass
class ParsedFile:
    path: str
    name: str
    parent_path: str
    size_bytes: int | None
    created_at: datetime | None
    modified_at: datetime | None
    accessed_at: datetime | None
    checksum: str | None
    is_directory: bool
    file_uid: int | None
```

Tape-level output should include:

```python
@dataclass
class ParsedTape:
    barcode: str
    volume_uuid: str | None
    generation: int | None
    update_time: datetime | None
    partition: str | None
    start_block: int | None
    mode: Literal["snapshot"]
    file_count: int
    directory_count: int
    files: Iterator[ParsedFile]
```

Required parser behavior:

- Validate the root element and supported LTFS version.
- Read the root directory name as the barcode.
- Maintain directory context while streaming nested contents.
- Clear processed XML elements to keep memory bounded.
- Preserve timestamps and Unicode exactly enough for display and search.
- Read `ltfs.hash.sha1sum` when present.
- Treat optional fields as nullable.
- Reject missing critical identity or malformed numeric fields with a parse error.
- Treat the current observed `.schema` family as a complete snapshot.
- Do not delete or alter old database data during parsing.

### `.cm` parser

Parse the text report as optional metadata. Support units such as `MiB`, `GiB`, and `TiB`, preserving integer byte values in the database. Match `.cm` and `.schema` by exact base filename first. Do not associate an ambiguous report with a tape merely because the barcode looks similar.

Capacity source precedence should be explicit and stored:

```text
verified media report (.cm)
    > explicit user configuration override
    > schema-derived value when confirmed
    > calculated sum of file lengths
    > configured LTO default estimate
```

The implementation must not assume that the sum of XML file lengths equals physical tape usage; LTFS partition overhead, extents, wraps, and capacity loss can make them differ.

## 8. Transactional Import

Import a complete tape snapshot with this sequence:

```text
source stability check
    -> stream-parse XML
    -> batch-write staging data
    -> validate metadata and counts
    -> parse optional .cm report
    -> open one main-database transaction
    -> upsert tape metadata
    -> insert snapshot metadata
    -> replace active file rows in batches
    -> update tape statistics and active snapshot
    -> record successful ingest event
    -> commit
```

Use a temporary staging database or equivalent disk-backed staging mechanism so a parse failure never requires deleting the old active data first.

On any parse, validation, or database failure:

```text
rollback
retain previous active snapshot
ingest_events.status = failed
record the error
continue processing other source files
```

For snapshot mode, delete files absent from the new complete snapshot only inside the successful replacement transaction. Do not apply this behavior to a future incremental parser.

Enable SQLite WAL and foreign keys. Use batch inserts/executemany; never commit once per file.

## 9. Implementation Phases

### Phase 0: Bootstrap

Deliver:

- Python package structure.
- Vue, TypeScript, and Vite project.
- Configuration loader for Windows paths.
- Logging to console and rotating `logs/app.log`.
- SQLite engine and initial schema creation.
- FastAPI lifespan and `/api/health`.
- Minimal frontend shell and API client.

Acceptance:

```text
FastAPI starts.
SQLite initializes.
/api/health succeeds.
Frontend development server starts.
```

### Phase 1: Real parsers

Deliver:

- Streaming LTFS XML parser.
- Optional `.cm` media report parser.
- Parser-independent dataclasses.
- Small sanitized XML and CM fixtures.
- Parser tests for empty, nested, Unicode, malformed, and unsupported inputs.

Acceptance:

- The XM0001L5-shaped fixture parses correctly.
- A representative BK0026L5-sized source can be parsed without whole-file memory loading.
- File and directory counts are correct.
- Unicode paths and checksums survive parsing.

### Phase 2: Database and importer

Deliver:

- SQLAlchemy models and indexes.
- Snapshot and media report tables.
- Staging import.
- Single-transaction active snapshot replacement.
- Idempotent duplicate import behavior.
- Generation/update-time ordering.
- Import tests for rollback and stale snapshots.

Acceptance:

```text
real or fixture .schema -> SQLite
```

must support search-ready file rows, correct tape statistics, and old-data retention after failure.

### Phase 3: Scanning and manual ingestion

Deliver:

- Recursive `.schema`/`.cm` discovery.
- Startup scan.
- Source fingerprint comparison.
- Duplicate and stale snapshot suppression.
- `POST /api/ingest/scan` with background scan state.
- Scan progress and error reporting.

The scan endpoint must return promptly instead of waiting for a multi-gigabyte full scan to finish.

### Phase 4: Core API

Implement:

```http
GET  /api/status
GET  /api/dashboard
GET  /api/tapes
GET  /api/tapes/{id}
GET  /api/tapes/{id}/files
GET  /api/files/search
GET  /api/files/recent
GET  /api/ingest
POST /api/ingest/scan
GET  /api/settings
PUT  /api/settings
```

Search and directory browsing must be paginated. SQL must perform filtering and sorting. Do not fetch all files into Python.

Default and maximum page sizes:

```text
default: 50
maximum: 200
```

### Phase 5: Core frontend

Build in this order:

1. Dashboard.
2. Search.
3. Tape detail and directory browser.
4. Tape list.
5. Ingest status.
6. Settings.

The Search, Dashboard, and Tape Detail views are the MVP UI. Preserve a dense NAS/storage-management layout with a left navigation, top status bar, loading states, empty states, and clear import errors.

### Phase 6: Watcher and process monitor

Deliver:

- watchdog events for created, modified, and moved `.schema`/`.cm` files.
- Two-second debounce.
- Repeated size/mtime stability checks before parsing.
- Event deduplication.
- Periodic fallback scan.
- Watcher restart after settings path changes.
- `psutil` process state for `LTFSCopyGUI.exe`.

Deleting a source file must not immediately erase the last valid tape snapshot. Mark the source as missing and let a later confirmed scan decide what to do.

### Phase 7: Production, tests, and performance

Deliver:

- FastAPI static hosting of `frontend/dist`.
- `run.bat`.
- README with only verified commands.
- Backend unit and API tests.
- Frontend build verification.
- Import and search performance measurements.
- Validation with small, medium, and synthetic large datasets.

## 10. API and UI MVP

### Dashboard

Show:

- tape count
- total capacity
- remaining capacity
- file count
- tape usage table
- source path and health
- last scan and ingest times
- pending queue count
- LTFSCopyGUI process state
- recent files
- recent import errors
- manual scan button

### Search

Support at least:

- keyword search over file name/path
- tape filter
- extension filter
- pagination
- sorting
- Chinese file names and paths

Every result must make the tape barcode obvious and link to tape details.

### Tape detail

Show:

- Barcode
- Volume UUID
- LTO format
- active generation
- capacity, used, and free values in bytes-derived display units
- file and directory counts
- source file
- last index time
- paginated direct children for the selected path
- breadcrumb navigation

The UI displays the database index only; it does not access the physical tape.

## 11. Testing and Verification

Parser tests must cover:

- valid XML
- empty index
- nested directories
- Unicode and long paths
- timestamps
- lengths larger than 32-bit integers
- extended attributes and SHA-1
- malformed XML
- unsupported extension/version
- malformed `.cm` reports

Importer tests must cover:

- first import
- duplicate import
- newer generation
- stale generation ignored
- snapshot removal of missing files
- parse failure preserving old data
- transaction rollback
- batch import
- Unicode file names

Watcher tests must not depend on real timing or OS event delivery. Test debounce, stability, queue deduplication, and scheduling as isolated logic.

Run real-source verification in this order:

1. Small sanitized fixtures.
2. A small real `.schema` read-only sample.
3. The XM0001L5-sized sample.
4. The BK0026L5 sample with roughly 14,000 files.
5. Synthetic million-file search/import data.
6. Only then consider a complete source-directory scan.

Record parsing time, peak memory, staging size, database import time, and representative search latency. If `LIKE` is not fast enough at the target scale, add SQLite FTS5 based on measured evidence rather than preemptively adding it.

## 12. Completion Criteria

The MVP is complete when all of the following work:

1. Service starts on Windows.
2. SQLite initializes automatically.
3. A real LTFS XML `.schema` can be parsed and imported.
4. Unicode and nested paths are searchable.
5. Tape capacity and usage information are displayed with a stated source.
6. A file search result identifies its tape barcode.
7. A tape detail page browses indexed directories.
8. Manual scanning works without blocking the HTTP request.
9. New or modified Schema data is detected automatically.
10. A failed import leaves the previous valid snapshot available.
11. LTFSCopyGUI process presence is displayed.
12. Backend tests pass.
13. Frontend production build succeeds.
14. README documents the verified setup and run commands.

## 13. Explicitly Deferred

Do not add these to the MVP:

- authentication, users, or permissions
- tape writing or file restore
- direct tape-drive control
- LTFS mounting
- remote LTFSCopyGUI execution
- complex task scheduling
- WebSocket push updates
- Redis, Celery, or distributed workers
- PostgreSQL or Docker deployment
- cloud synchronization
- public Internet deployment
