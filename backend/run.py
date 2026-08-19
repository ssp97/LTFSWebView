"""Run the FastAPI service with the repository configuration.

Supports three launch modes:
  - python backend/run.py        (dev, script mode)
  - python -m backend.run        (module mode)
  - LTFSWebView.exe              (PyInstaller frozen exe)
"""

import multiprocessing
import sys
from pathlib import Path


def _import_app():
    """Robustly import app regardless of launch mode."""
    # Frozen exe: `app` is top-level (backend is pathex)
    # Dev script: backend/run.py adds backend to sys.path, so `app` works
    # Module mode: `backend.app` is the proper package
    last_error = None
    for mod_config, mod_main in [
        ("app.config", "app.main"),
        ("backend.app.config", "backend.app.main"),
    ]:
        try:
            config_mod = __import__(mod_config, fromlist=["AppConfig"])
            main_mod = __import__(mod_main, fromlist=["app", "create_app"])
            return config_mod, main_mod
        except ImportError as exc:
            last_error = exc
            continue
    raise ImportError("cannot import app config/main: %s" % last_error)


def main() -> None:
    # Required for PyInstaller multiprocessing on Windows
    multiprocessing.freeze_support()

    config_mod, main_mod = _import_app()
    AppConfig = config_mod.AppConfig
    app = main_mod.app

    # Use the config already loaded with the app (handles frozen PROJECT_ROOT)
    # but allow an explicit reload if config.yaml changed between import and run.
    try:
        config = AppConfig.load()
        # Keep app.state in sync for the initial uvicorn host/port
        # (startup event will later apply DB-backed runtime config)
        host = config.host
        port = config.port
        log_level = config.log_level
    except Exception:
        # Fallback to app state's config
        config = getattr(app.state, "config", None)
        host = getattr(config, "host", "0.0.0.0") if config else "0.0.0.0"
        port = getattr(config, "port", 27888) if config else 27888
        log_level = getattr(config, "log_level", "INFO") if config else "INFO"

    # Informative console output for exe users
    is_frozen = getattr(sys, "frozen", False)
    exe_info = f" ({sys.executable})" if is_frozen else ""
    print(f"LTFS WebView{exe_info} starting at http://{host}:{port}", flush=True)
    if config is not None:
        print(f"  Database: {config.database_path}", flush=True)
        print(f"  Source:   {config.source_path}", flush=True)
        print(f"  Logs:     {config.log_path}", flush=True)
        if getattr(app.state, "frontend_dist", None):
            print(f"  Frontend: {app.state.frontend_dist}", flush=True)
        else:
            print("  Frontend: not bundled (API-only mode)", flush=True)
    print("  Press Ctrl+C to stop", flush=True)

    import uvicorn

    # uvicorn.run with app object works for both dev and frozen
    # Use log_level lowercased as uvicorn expects
    uvicorn.run(app, host=host, port=port, log_level=log_level.lower())


if __name__ == "__main__":
    main()
