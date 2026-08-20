"""Persisted runtime settings and configuration conversion helpers."""

from dataclasses import replace
from pathlib import Path
from typing import Any, Dict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import AppConfig, with_runtime_settings
from ..db.models import AppSetting


SETTING_KEYS = (
    "source_path",
    "batch_size",
    "stability_checks",
    "stability_delay_seconds",
    "startup_scan",
    "watch_enabled",
    "watch_debounce_seconds",
    "periodic_scan_seconds",
    "slow_search_threshold_ms",
)


def _config_values(config: AppConfig) -> Dict[str, Any]:
    return {
        "source_path": str(config.source_path),
        "batch_size": config.batch_size,
        "stability_checks": config.stability_checks,
        "stability_delay_seconds": config.stability_delay_seconds,
        "startup_scan": config.startup_scan,
        "watch_enabled": config.watch_enabled,
        "watch_debounce_seconds": config.watch_debounce_seconds,
        "periodic_scan_seconds": config.periodic_scan_seconds,
        "slow_search_threshold_ms": config.slow_search_threshold_ms,
    }


def load_runtime_config(session: Session, config: AppConfig) -> AppConfig:
    values = _config_values(config)
    for setting in session.scalars(select(AppSetting)).all():
        if setting.key in SETTING_KEYS:
            values[setting.key] = setting.value
    # Values are stored as text to keep the table portable; convert each type
    # before applying validation in with_runtime_settings.
    for key in ("batch_size", "stability_checks", "slow_search_threshold_ms"):
        if key in values:
            values[key] = int(values[key])
    for key in ("stability_delay_seconds", "watch_debounce_seconds", "periodic_scan_seconds"):
        if key in values:
            values[key] = float(values[key])
    for key in ("startup_scan", "watch_enabled"):
        if key in values:
            values[key] = str(values[key]).lower() in {"1", "true", "yes", "on"}
    return with_runtime_settings(config, values)


def settings_payload(config: AppConfig) -> Dict[str, Any]:
    values = _config_values(config)
    values["source_path_exists"] = config.source_path.is_dir()
    return values


def save_runtime_settings(session: Session, values: Dict[str, Any]) -> None:
    for key, value in values.items():
        if key not in SETTING_KEYS:
            continue
        setting = session.scalar(select(AppSetting).where(AppSetting.key == key))
        serialized = str(value)
        if setting is None:
            session.add(AppSetting(key=key, value=serialized))
        else:
            setting.value = serialized
