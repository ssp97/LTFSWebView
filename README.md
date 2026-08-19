# LTFS WebView

Windows LAN service for indexing LTFS XML snapshots produced by LTFSCopyGUI.

The current increment includes the Python application bootstrap, SQLite schema, streaming LTFS XML parser, `.cm` media report parser, transactional snapshot import, recursive scanner, watchdog-based change detection, paginated API, and a Vue/Vite frontend MVP.

## Backend

The service reads `config.yaml`. It does not modify the configured LTFSCopyGUI source directory.

```text
python backend/run.py
```

The default source directory is `C:\App\LTFSCopyGUI\schema`. Runtime settings can also be changed from the Settings page or the `/api/settings` endpoint. The service does not modify the configured LTFSCopyGUI source directory.

Health endpoint:

```text
http://localhost:27888/api/health
```

## Tests

```text
python -m pytest backend/tests -q
```

The backend tests use only small sanitized fixtures. A real read-only validation has also been run against the external BK0026L5 index with 13,774 files and 472 directories.

## Frontend

Node.js/npm is required for frontend development. On this Windows machine Node.js LTS was installed with Scoop:

```text
scoop install nodejs-lts
```

Run the frontend commands from `frontend`:

```text
npm install
npm run dev
npm run build
```

The production build is emitted to `frontend/dist` and is served by FastAPI when present. If a newly installed Scoop executable is not yet in the current shell PATH, open a new shell or use the resolved Scoop Node.js path.

## Packaging (Windows exe)

Build a single portable exe that bundles the Python service and Vue frontend. No Python or Node.js needed on the target machine.

Prerequisites (build machine only):

```text
scoop install nodejs-lts
pip install -r backend/requirements.txt   # includes pyinstaller
```

Build (from repo root):

```text
# Option A: helper script (ensures frontend/dist, then PyInstaller)
python build_exe.py
# or force frontend rebuild:
python build_exe.py --frontend

# Option B: manual steps
npm run build            # from frontend/
python -m PyInstaller --noconfirm --clean LTFSWebView.spec

# Option C: double-click
build.bat
```

Output:

```text
dist/LTFSWebView.exe   # single file, ~30-60 MB
```

Run:

```text
dist/LTFSWebView.exe
# -> http://localhost:27888 , http://<lan-ip>:27888
# Logs: console + logs/app.log (alongside exe)
# Data: data/ltfs.db (alongside exe)
# Config: config.yaml (alongside exe; bundled default used if missing)
# Ctrl+C to stop
```

The exe is `console=True` (visible console for LAN service); `onefile` unpacks to a temp dir on each launch. For an `onedir` folder distribution, see `python build_exe.py --onedir` help and `LTFSWebView.spec`.
