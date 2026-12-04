"""Typed, immutable settings models consumed by the whole framework."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

FRAMEWORK_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = FRAMEWORK_ROOT / "projects"
PROJECT_DIR_ENV = "QA_PROJECT_DIR"

SUPPORTED_BROWSERS = ("chromium", "firefox", "webkit")
ARTIFACT_MODES = ("off", "on", "retain-on-failure")


def project_root() -> Path:
    """Directory of the project under test: $QA_PROJECT_DIR, else the working directory."""
    return Path(os.getenv(PROJECT_DIR_ENV) or Path.cwd()).resolve()


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str = field(repr=False)

    @property
    def is_complete(self) -> bool:
        return bool(self.username and self.password)


@dataclass(frozen=True)
class HealingSettings:
    enabled: bool = True
    primary_timeout_ms: int = 5000
    fuzzy_threshold: float = 0.6


@dataclass(frozen=True)
class UISettings:
    base_url: str
    browser: str
    headless: bool
    slow_mo_ms: int
    viewport_width: int
    viewport_height: int
    default_timeout_ms: int
    navigation_timeout_ms: int
    trace_mode: str
    video_mode: str
    test_id_attribute: str
    credentials: Credentials
    healing: HealingSettings = field(default_factory=HealingSettings)
    step_screenshots: bool = False


@dataclass(frozen=True)
class RetrySettings:
    total: int
    backoff_factor: float
    status_forcelist: tuple[int, ...]


@dataclass(frozen=True)
class APISettings:
    base_url: str
    timeout_seconds: float
    max_response_time_ms: int
    verify_ssl: bool
    retry: RetrySettings
    credentials: Credentials


@dataclass(frozen=True)
class DatabaseSettings:
    enabled: bool
    dialect: str
    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)
    pool_size: int = 5
    connect_timeout_seconds: int = 5


@dataclass(frozen=True)
class ArtifactSettings:
    screenshots_dir: Path
    traces_dir: Path
    videos_dir: Path


@dataclass(frozen=True)
class LoggingSettings:
    level: str
    directory: Path


@dataclass(frozen=True)
class Settings:
    environment: str
    ui: UISettings
    api: APISettings
    database: DatabaseSettings
    logging: LoggingSettings
    artifacts: ArtifactSettings
