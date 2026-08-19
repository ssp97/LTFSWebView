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

The backend test suite currently passes with 19 tests. It covers sanitized parser fixtures, transactional import behavior, scan behavior, watcher debounce behavior, settings persistence, empty-barcode fallback, paginated API responses, browser schema upload, tape deletion, and clearing source schema files.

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
