# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LTFS WebView single-file Windows exe.

Build with:
    pyinstaller --noconfirm --clean LTFSWebView.spec
or via the helper script:
    python build_exe.py
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None

# Collect dynamic imports for packages that rely on runtime discovery.
# collect_all returns (datas, binaries, hiddenimports)
uvicorn_datas, uvicorn_binaries, uvicorn_hidden = collect_all("uvicorn")
sqlalchemy_datas, sqlalchemy_binaries, sqlalchemy_hidden = collect_all("sqlalchemy")
watchdog_datas, watchdog_binaries, watchdog_hidden = collect_all("watchdog")
lxml_datas, lxml_binaries, lxml_hidden = collect_all("lxml")

# Httpx/starlette/fastapi may need additional submodules
extra_hidden = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "multipart.multipart",
    "python_multipart",
    "psutil",
    "yaml",
    "watchdog.observers.read_directory_changes",
    "lxml.etree",
    "lxml._elementpath",
    "lxml.builder",
    "sqlite3",
    "xml.etree.ElementTree",
]

hiddenimports = []
hiddenimports += uvicorn_hidden
hiddenimports += sqlalchemy_hidden
hiddenimports += watchdog_hidden
hiddenimports += lxml_hidden
hiddenimports += extra_hidden
hiddenimports += collect_submodules("app")
hiddenimports += collect_submodules("backend.app")
# Deduplicate
hiddenimports = sorted(set(hiddenimports))

datas = []
datas += uvicorn_datas
datas += sqlalchemy_datas
datas += watchdog_datas
datas += lxml_datas
# Frontend: bundled Vue production build
datas += [("frontend/dist", "frontend/dist")]
# Config + sample fixtures (fallback defaults, alongside exe takes precedence)
datas += [("config.yaml", ".")]
# Optional: include samples for offline demo
try:
    if Path("samples").exists():
        datas += [("samples", "samples")]
except Exception:
    pass

binaries = []
binaries += uvicorn_binaries
binaries += sqlalchemy_binaries
binaries += watchdog_binaries
binaries += lxml_binaries

a = Analysis(
    ["backend/run.py"],
    pathex=[str(Path("backend").resolve()), str(Path(".").resolve())],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="LTFSWebView",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

# For onedir builds, uncomment the following COLLECT section and add `a.datas` to EXE above:
# coll = COLLECT(
#     exe,
#     a.binaries,
#     a.zipfiles,
#     a.datas,
#     strip=False,
#     upx=True,
#     upx_exclude=[],
#     name="LTFSWebView",
# )
