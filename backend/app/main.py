"""FastAPI application entry point for the first runnable increment."""

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import AppConfig
from .db.session import create_engine_for_config, database_is_usable, initialize_database, session_factory
from .logging_setup import configure_logging
from .api.routes import router
from .services.scanner import ScanManager
from .services.settings import load_runtime_config
from .services.watcher import SourceWatcher


config = AppConfig.load()
configure_logging(config.log_path, config.log_level)
logger = logging.getLogger(__name__)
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


frontend_dist = config.project_root / "frontend" / "dist"
if frontend_dist.is_dir():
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
