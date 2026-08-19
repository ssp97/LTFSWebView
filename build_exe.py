#!/usr/bin/env python3
"""Helper to build the Windows single-file exe.

Steps:
  1. Ensure frontend production build exists (frontend/dist)
     - runs `npm run build` if needed or on --frontend
  2. Invoke PyInstaller with LTFSWebView.spec

Usage:
  python build_exe.py                 # incremental (frontend only if missing)
  python build_exe.py --frontend      # force rebuild frontend
  python build_exe.py --onedir        # build onedir folder instead of onefile
  python build_exe.py --clean         # clean build dirs first
  python build_exe.py --no-build-frontend  # skip frontend step

Requires:
  - Node.js + npm (for frontend)
  - PyInstaller (pip install pyinstaller)
"""

import argparse
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
SPEC = ROOT / "LTFSWebView.spec"


def run(cmd, cwd=None, check=True):
    print(f"$ {' '.join(cmd) if isinstance(cmd, list) else cmd}  (cwd={cwd or ROOT})", flush=True)
    result = subprocess.run(cmd, cwd=str(cwd) if cwd else None, shell=False)
    if check and result.returncode != 0:
        raise SystemExit(result.returncode)
    return result


def ensure_frontend(force: bool = False, skip: bool = False):
    if skip:
        print("Skipping frontend build (--no-build-frontend)", flush=True)
        return
    if DIST.is_dir() and not force:
        # Check if dist appears stale vs src
        # Simple heuristic: if dist exists and has index.html, assume ok
        if (DIST / "index.html").exists():
            print(f"Frontend dist already exists at {DIST}, skipping build (use --frontend to force)", flush=True)
            return
    print("Building frontend (npm run build)...", flush=True)
    # Try to ensure npm is on PATH (Scoop case)
    # The AGENTS.md notes Scoop path refresh; try to locate npm via scoop if needed
    npm_cmd = shutil.which("npm")
    if npm_cmd is None:
        # Try Scoop shims
        scoop_npm = pathlib.Path(r"C:\App\scoop\shims\npm.cmd")
        if scoop_npm.exists():
            npm_cmd = str(scoop_npm)
        else:
            # Try nodejs-lts prefix
            try:
                scoop_root = subprocess.run(["scoop", "prefix", "nodejs-lts"], capture_output=True, text=True, shell=True)
                if scoop_root.returncode == 0:
                    node_root = pathlib.Path(scoop_root.stdout.strip())
                    cand = node_root / "npm.cmd"
                    if cand.exists():
                        npm_cmd = str(cand)
            except Exception:
                pass
    if npm_cmd is None:
        print("ERROR: npm not found. Install Node.js LTS via `scoop install nodejs-lts`", flush=True)
        raise SystemExit(1)

    # Use npm.cmd on Windows if needed
    if sys.platform == "win32" and npm_cmd.endswith("npm"):
        npm_cmd += ".cmd" if not npm_cmd.endswith(".cmd") else ""
        if not pathlib.Path(npm_cmd).exists() and shutil.which("npm.cmd"):
            npm_cmd = shutil.which("npm.cmd")

    # Ensure node is available
    node_which = shutil.which("node")
    if node_which is None:
        print("WARNING: node not found on PATH, npm build may fail", flush=True)

    # Refresh PATH for npm if Scoop
    # Run: npm run build
    # Use shell=True on Windows to handle .cmd
    try:
        subprocess.run([npm_cmd, "run", "build"], cwd=str(FRONTEND), check=True, shell=(sys.platform == "win32"))
    except FileNotFoundError:
        # Fallback to shell
        subprocess.run(f'"{npm_cmd}" run build', cwd=str(FRONTEND), check=True, shell=True)

    if not (DIST / "index.html").exists():
        print(f"ERROR: frontend build did not produce {DIST / 'index.html'}", flush=True)
        raise SystemExit(1)
    print(f"Frontend built to {DIST}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Build LTFSWebView Windows exe")
    parser.add_argument("--frontend", action="store_true", help="force rebuild frontend")
    parser.add_argument("--no-build-frontend", action="store_true", help="skip frontend build step")
    parser.add_argument("--onedir", action="store_true", help="build onedir (folder) instead of onefile")
    parser.add_argument("--clean", action="store_true", help="clean build/dist before PyInstaller")
    parser.add_argument("--spec", type=str, default=str(SPEC), help="path to spec file")
    args = parser.parse_args()

    if not pathlib.Path(args.spec).exists():
        print(f"Spec not found: {args.spec}", flush=True)
        raise SystemExit(1)

    ensure_frontend(force=args.frontend, skip=args.no_build_frontend)

    # Verify PyInstaller
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller not found. Install with: pip install pyinstaller", flush=True)
        raise SystemExit(1)

    if args.clean:
        for d in [ROOT / "build", ROOT / "dist"]:
            if d.exists():
                print(f"Cleaning {d}", flush=True)
                shutil.rmtree(d, ignore_errors=True)
            # PyInstaller creates __pycache__? not needed

    # For onedir we need to patch spec to use COLLECT. Instead we invoke pyinstaller with extra args.
    # Simplest: if --onedir, we call pyinstaller without spec but with CLI.
    # But spec is onefile; for onedir we can generate variant.
    # We'll handle by invoking pyinstaller on spec and then noting that spec produces onefile.
    # If user wants onedir, we provide instruction to edit spec COLLECT.
    if args.onedir:
        print("WARNING: --onedir requested but LTFSWebView.spec is onefile.", flush=True)
        print("  To build onedir, uncomment COLLECT at bottom of spec or run:", flush=True)
        print("  pyinstaller --noconfirm --clean --onedir --add-data \"frontend/dist;frontend/dist\" --add-data \"config.yaml;.\" backend/run.py --name LTFSWebView", flush=True)
        print("  Continuing with onefile build...", flush=True)

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", args.spec]
    print(f"Running PyInstaller: {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    exe = ROOT / "dist" / "LTFSWebView.exe"
    if exe.exists():
        size_mb = exe.stat().st_size / (1024 * 1024)
        print(f"\nBuild succeeded: {exe} ({size_mb:.1f} MB)", flush=True)
        print("Run with: .\\dist\\LTFSWebView.exe", flush=True)
        print("Config:   .\\config.yaml (alongside exe, editable)", flush=True)
        print("Data:     .\\data\\ltfs.db (alongside exe)", flush=True)
    else:
        # Onedir case
        folder = ROOT / "dist" / "LTFSWebView"
        if folder.is_dir():
            print(f"\nBuild succeeded (onedir): {folder}", flush=True)
        else:
            print("\nBuild finished but output not found in dist/", flush=True)
            print("Check PyInstaller logs above.", flush=True)


if __name__ == "__main__":
    main()
