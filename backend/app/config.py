"""Application configuration loaded from the repository YAML file."""

import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


def _get_executable_dir() -> Optional[Path]:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def _get_project_root() -> Path:
    exe_dir = _get_executable_dir()
    if exe_dir is not None:
        return exe_dir
    return Path(__file__).resolve().parents[2]


def _get_bundle_root() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass is not None:
        return Path(meipass)
    return _get_project_root()


PROJECT_ROOT = _get_project_root()
BUNDLE_ROOT = _get_bundle_root()


def _resolve_config_path(explicit: Optional[Path]) -> Path:
    if explicit is not None:
        return explicit
    # Frozen exe: prefer config alongside exe, then bundled config
    if getattr(sys, "frozen", False):
        exe_config = PROJECT_ROOT / "config.yaml"
        if exe_config.exists():
            return exe_config
        bundle_config = BUNDLE_ROOT / "config.yaml"
        if bundle_config.exists() and bundle_config != exe_config:
            return bundle_config
    return PROJECT_ROOT / "config.yaml"


def _as_path(value: Any, base: Path) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else base / path


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class AppConfig:
    project_root: Path
    source_path: Path
    database_path: Path
    host: str
    port: int
    log_path: Path
    log_level: str
    batch_size: int
    stability_checks: int
    stability_delay_seconds: float
    startup_scan: bool = False
    watch_enabled: bool = True
    watch_debounce_seconds: float = 2.0
    periodic_scan_seconds: float = 300.0
    slow_search_threshold_ms: int = 800

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        config_path = _resolve_config_path(path)
        raw: Dict[str, Any] = {}
        if config_path.exists():
            with config_path.open("r", encoding="utf-8") as stream:
                loaded = yaml.safe_load(stream) or {}
                if not isinstance(loaded, dict):
                    raise ValueError("config.yaml must contain a mapping")
                raw = loaded

        source = raw.get("source", {}) or {}
        database = raw.get("database", {}) or {}
        service = raw.get("service", {}) or {}
        logging = raw.get("logging", {}) or {}
        scan = raw.get("scan", {}) or {}
        watch = raw.get("watch", {}) or {}
        search = raw.get("search", {}) or {}

        batch_size = int(scan.get("batch_size", 1000))
        if batch_size < 1:
            raise ValueError("scan.batch_size must be positive")

        stability_checks = int(scan.get("stability_checks", 2))
        if stability_checks < 1:
            raise ValueError("scan.stability_checks must be positive")

        # slow search threshold: search.slow_log_threshold_ms preferred, fallback to search.slow_threshold_ms
        # or logging.slow_search_threshold_ms for backward compat
        raw_threshold = search.get(
            "slow_log_threshold_ms",
            search.get(
                "slow_threshold_ms",
                logging.get("slow_search_threshold_ms", logging.get("slow_threshold_ms", 800)),
            ),
        )
        try:
            slow_search_threshold_ms = int(raw_threshold)
        except (TypeError, ValueError):
            raise ValueError("search.slow_log_threshold_ms must be an integer (milliseconds)")
        if slow_search_threshold_ms < 0:
            raise ValueError("search.slow_log_threshold_ms cannot be negative")

        return cls(
            project_root=PROJECT_ROOT,
            source_path=_as_path(source.get("path", r"C:\App\LTFSCopyGUI\schema"), PROJECT_ROOT),
            database_path=_as_path(database.get("path", "data/ltfs.db"), PROJECT_ROOT),
            host=str(service.get("host", "0.0.0.0")),
            port=int(service.get("port", 27888)),
            log_path=_as_path(logging.get("path", "logs/app.log"), PROJECT_ROOT),
            log_level=str(logging.get("level", "INFO")).upper(),
            batch_size=batch_size,
            stability_checks=stability_checks,
            stability_delay_seconds=float(scan.get("stability_delay_seconds", 1.0)),
            startup_scan=_as_bool(scan.get("startup_scan", False)),
            watch_enabled=_as_bool(watch.get("enabled", True)),
            watch_debounce_seconds=float(watch.get("debounce_seconds", 2.0)),
            periodic_scan_seconds=float(watch.get("periodic_scan_seconds", 300.0)),
            slow_search_threshold_ms=slow_search_threshold_ms,
        )


def with_runtime_settings(config: AppConfig, values: Dict[str, Any]) -> AppConfig:
    """Return a validated config copy with persisted runtime overrides."""

    updates: Dict[str, Any] = {}
    if "source_path" in values:
        source_path = Path(str(values["source_path"]))
        updates["source_path"] = source_path if source_path.is_absolute() else config.project_root / source_path
    for key, converter in (
        ("batch_size", int),
        ("stability_checks", int),
        ("stability_delay_seconds", float),
        ("watch_debounce_seconds", float),
        ("periodic_scan_seconds", float),
        ("slow_search_threshold_ms", int),
    ):
        if key in values:
            updates[key] = converter(values[key])
    if "startup_scan" in values:
        updates["startup_scan"] = _as_bool(values["startup_scan"])
    if "watch_enabled" in values:
        updates["watch_enabled"] = _as_bool(values["watch_enabled"])

    result = replace(config, **updates)
    if result.batch_size < 1:
        raise ValueError("batch_size must be positive")
    if result.stability_checks < 1:
        raise ValueError("stability_checks must be positive")
    if result.stability_delay_seconds < 0:
        raise ValueError("stability_delay_seconds cannot be negative")
    if result.watch_debounce_seconds < 0:
        raise ValueError("watch_debounce_seconds cannot be negative")
    if result.periodic_scan_seconds < 0:
        raise ValueError("periodic_scan_seconds cannot be negative")
    if result.slow_search_threshold_ms < 0:
        raise ValueError("slow_search_threshold_ms cannot be negative")
    return result
