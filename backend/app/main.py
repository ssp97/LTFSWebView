"""FastAPI application entry point for the first runnable increment."""

import logging
import sys
from pathlib import Path

from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import AppConfig, BUNDLE_ROOT, PROJECT_ROOT
from .db.session import create_engine_for_config, database_is_usable, initialize_database, session_factory
from .logging_setup import configure_logging
from .api.routes import router
from .services.scanner import ScanManager
from .services.settings import load_runtime_config
from .services.watcher import SourceWatcher


logger = logging.getLogger(__name__)


def _resolve_frontend_dist(config: AppConfig) -> Optional[Path]:
    """Locate the bundled Vue dist directory for both dev and frozen exe.

    Search order:
      1. PyInstaller _MEIPASS/frontend/dist (onefile)
      2. BUNDLE_ROOT/frontend/dist
      3. config.project_root/frontend/dist (exe dir or dev root)
      4. PROJECT_ROOT/frontend/dist (fallback)
      5. Fallback via __file__ relative (robust for import-time)
    """
    candidates: list[Optional[Path]] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass is not None:
        candidates.append(Path(meipass) / "frontend" / "dist")
    try:
        candidates.append(BUNDLE_ROOT / "frontend" / "dist")
    except Exception:
        pass
    try:
        candidates.append(config.project_root / "frontend" / "dist")
    except Exception:
        pass
    try:
        if PROJECT_ROOT != config.project_root:
            candidates.append(PROJECT_ROOT / "frontend" / "dist")
    except Exception:
        pass
    # Extra fallback: relative to this file (covers dev without config)
    try:
        candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
        candidates.append(Path(__file__).resolve().parents[1] / "frontend" / "dist")
    except Exception:
        pass
    for cand in candidates:
        if cand is not None and cand.is_dir():
            return cand
    return None


def create_app() -> FastAPI:
    """Factory used by both dev server and frozen exe."""
    config = AppConfig.load()
    configure_logging(config.log_path, config.log_level)
    engine = create_engine_for_config(config)

    app = FastAPI(title="LTFS WebView", version="0.1.0")
    app.state.config = config
    app.state.engine = engine
    app.state.session_factory = session_factory(engine)
    app.state.scan_manager = ScanManager(engine, config)
    app.state.watcher = SourceWatcher(app.state.scan_manager, config)
    app.include_router(router)

    @app.on_event("startup")
    def startup() -> None:
        active_engine = app.state.engine
        initialize_database(active_engine)
        # Best-effort backfill for legacy tapes that have LTO generation but
        # no authoritative media report.  Uses the same LTFS/native estimate
        # as the importer so existing rows become searchable with capacity.
        try:
            from .services.capacity import backfill_tape_estimates

            backfilled = backfill_tape_estimates(active_engine)
            if backfilled:
                logger.info("backfilled %d tape(s) with LTO capacity estimates", backfilled)
        except Exception as exc:  # pragma: no cover
            logger.warning("LTO capacity backfill failed: %s", exc)
        runtime_session = app.state.session_factory()
        try:
            runtime_config = load_runtime_config(runtime_session, app.state.config)
        finally:
            runtime_session.close()
        app.state.config = runtime_config
        app.state.scan_manager.update_engine(app.state.engine)
        app.state.scan_manager.update_config(runtime_config)
        app.state.watcher.update_config(runtime_config)
        logger.info("database initialized at %s", runtime_config.database_path)
        if runtime_config.startup_scan:
            app.state.scan_manager.start()

    @app.on_event("shutdown")
    def shutdown() -> None:
        app.state.watcher.stop()
        app.state.scan_manager.shutdown()

    @app.get("/api/health")
    def health(request: Request) -> dict:
        runtime_config = request.app.state.config
        return {
            "status": "ok" if database_is_usable(request.app.state.engine) else "error",
            "service": "ltfs-webview",
            "version": app.version,
            "database": str(runtime_config.database_path),
        }

    frontend_dist = _resolve_frontend_dist(config)
    if frontend_dist is not None and frontend_dist.is_dir():
        assets = frontend_dist / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{path:path}")
        def frontend(path: str):
            if path == "api" or path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            requested = frontend_dist / path
            if path and requested.is_file() and frontend_dist in requested.parents:
                return FileResponse(str(requested))
            return FileResponse(str(frontend_dist / "index.html"))

        app.state.frontend_dist = frontend_dist
        logger.info("frontend dist mounted at %s", frontend_dist)
    else:
        # Store None for introspection; API-only mode
        app.state.frontend_dist = None
        if getattr(sys, "frozen", False):
            logger.warning("frontend dist not found; running in API-only mode")
        else:
            logger.info("frontend dist not found at %s; API-only mode", frontend_dist)

    return app


# Global instance for `uvicorn backend.run:app` and tests (`from backend.app.main import app`)
app = create_app()
