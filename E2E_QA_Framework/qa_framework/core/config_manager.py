"""Loads layered configuration: config.yaml -> environments/<env>.yaml -> environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import (
    ARTIFACT_MODES,
    SUPPORTED_BROWSERS,
    APISettings,
    ArtifactSettings,
    Credentials,
    DatabaseSettings,
    HealingSettings,
    LoggingSettings,
    RetrySettings,
    Settings,
    UISettings,
    project_root,
)

_TRUE_VALUES = {"1", "true", "yes", "on"}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return a new dict where nested keys of ``override`` replace those of ``base``."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigurationError(f"Configuration file not found: {path}")
    with path.open(encoding="utf-8") as handle:
        content = yaml.safe_load(handle) or {}
    if not isinstance(content, dict):
        raise ConfigurationError(f"Configuration file must contain a mapping: {path}")
    return content


def _env(name: str, default: Any = None) -> Any:
    value = os.getenv(name)
    return default if value is None or value == "" else value


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in _TRUE_VALUES


def _artifact_mode(value: Any, field_name: str) -> str:
    # YAML 1.1 parses bare on/off as booleans; normalise them back.
    if isinstance(value, bool):
        value = "on" if value else "off"
    mode = str(value).strip().lower()
    if mode not in ARTIFACT_MODES:
        raise ConfigurationError(f"{field_name} must be one of {ARTIFACT_MODES}, got '{value}'")
    return mode


def available_environments(project_dir: Path) -> list[str]:
    return sorted(p.stem for p in (project_dir / "config" / "environments").glob("*.yaml"))


class ConfigManager:
    """Builds a validated :class:`Settings` object for one project and environment."""

    def __init__(
        self,
        environment: str | None = None,
        env_file: Path | None = None,
        project_dir: Path | None = None,
    ) -> None:
        self.project_dir = (project_dir or project_root()).resolve()
        load_dotenv(env_file or self.project_dir / ".env", override=False)
        self.environment = (environment or _env("TEST_ENV", "qa")).lower()

    def load(self) -> Settings:
        config_dir = self.project_dir / "config"
        env_file = config_dir / "environments" / f"{self.environment}.yaml"
        if not env_file.is_file():
            raise ConfigurationError(
                f"Unknown environment '{self.environment}' for project {self.project_dir.name}. "
                f"Available: {available_environments(self.project_dir)}"
            )
        raw = deep_merge(_read_yaml(config_dir / "config.yaml"), _read_yaml(env_file))
        return self._build(raw)

    def _path(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else self.project_dir / path

    def _build(self, raw: dict[str, Any]) -> Settings:
        try:
            ui_raw, api_raw, db_raw = raw["ui"], raw["api"], raw["database"]
            log_raw, art_raw = raw["logging"], raw["artifacts"]
        except KeyError as exc:
            raise ConfigurationError(f"Missing configuration section: {exc}") from exc

        browser = str(_env("BROWSER", ui_raw["browser"])).lower()
        if browser not in SUPPORTED_BROWSERS:
            raise ConfigurationError(f"Unsupported browser '{browser}'. Use {SUPPORTED_BROWSERS}")
        healing_raw = ui_raw.get("healing", {}) or {}

        ui = UISettings(
            base_url=str(_env("BASE_URL", ui_raw["base_url"])).rstrip("/"),
            browser=browser,
            headless=_to_bool(_env("HEADLESS", ui_raw["headless"])),
            slow_mo_ms=int(_env("SLOW_MO_MS", ui_raw.get("slow_mo_ms", 0))),
            viewport_width=int(ui_raw["viewport"]["width"]),
            viewport_height=int(ui_raw["viewport"]["height"]),
            default_timeout_ms=int(ui_raw["default_timeout_ms"]),
            navigation_timeout_ms=int(ui_raw["navigation_timeout_ms"]),
            trace_mode=_artifact_mode(_env("TRACE_MODE", ui_raw["trace_mode"]), "trace_mode"),
            video_mode=_artifact_mode(_env("VIDEO_MODE", ui_raw["video_mode"]), "video_mode"),
            test_id_attribute=str(ui_raw.get("test_id_attribute", "data-testid")),
            credentials=Credentials(_env("UI_USERNAME", ""), _env("UI_PASSWORD", "")),
            healing=HealingSettings(
                enabled=_to_bool(_env("HEALING", healing_raw.get("enabled", True))),
                primary_timeout_ms=int(healing_raw.get("primary_timeout_ms", 5000)),
                fuzzy_threshold=float(healing_raw.get("fuzzy_threshold", 0.6)),
            ),
            step_screenshots=_to_bool(
                _env("STEP_SCREENSHOTS", ui_raw.get("step_screenshots", False))
            ),
        )

        retry_raw = api_raw.get("retry", {})
        api = APISettings(
            base_url=str(_env("API_BASE_URL", api_raw["base_url"])).rstrip("/"),
            timeout_seconds=float(api_raw["timeout_seconds"]),
            max_response_time_ms=int(api_raw["max_response_time_ms"]),
            verify_ssl=_to_bool(api_raw.get("verify_ssl", True)),
            retry=RetrySettings(
                total=int(retry_raw.get("total", 0)),
                backoff_factor=float(retry_raw.get("backoff_factor", 0)),
                status_forcelist=tuple(retry_raw.get("status_forcelist", ())),
            ),
            credentials=Credentials(_env("API_USERNAME", ""), _env("API_PASSWORD", "")),
        )

        database = DatabaseSettings(
            enabled=_to_bool(_env("DB_ENABLED", db_raw["enabled"])),
            dialect=str(db_raw["dialect"]),
            host=str(_env("DB_HOST", db_raw["host"])),
            port=int(_env("DB_PORT", db_raw["port"])),
            name=str(_env("DB_NAME", db_raw["name"])),
            user=str(_env("DB_USER", "")),
            password=str(_env("DB_PASSWORD", "")),
            pool_size=int(db_raw.get("pool_size", 5)),
            connect_timeout_seconds=int(db_raw.get("connect_timeout_seconds", 5)),
        )

        return Settings(
            environment=self.environment,
            ui=ui,
            api=api,
            database=database,
            logging=LoggingSettings(
                level=str(_env("LOG_LEVEL", log_raw["level"])).upper(),
                directory=self._path(log_raw["directory"]),
            ),
            artifacts=ArtifactSettings(
                screenshots_dir=self._path(art_raw["screenshots_dir"]),
                traces_dir=self._path(art_raw["traces_dir"]),
                videos_dir=self._path(art_raw["videos_dir"]),
            ),
        )


@lru_cache(maxsize=4)
def get_settings(environment: str | None = None) -> Settings:
    """Cached accessor used by fixtures and helpers."""
    return ConfigManager(environment).load()
