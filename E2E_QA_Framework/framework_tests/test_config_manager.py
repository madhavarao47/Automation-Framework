"""Unit tests for qa_framework.core.config_manager against a throwaway project."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from qa_framework.core.config_manager import ConfigManager, available_environments, deep_merge
from qa_framework.core.exceptions import ConfigurationError

_ENV_VARS = (
    "TEST_ENV",
    "BASE_URL",
    "API_BASE_URL",
    "BROWSER",
    "HEADLESS",
    "TRACE_MODE",
    "VIDEO_MODE",
    "LOG_LEVEL",
    "DB_ENABLED",
    "DB_HOST",
    "DB_USER",
    "DB_PASSWORD",
)

_BASE_CONFIG = {
    "ui": {
        "base_url": "https://ui.example.test",
        "browser": "chromium",
        "headless": True,
        "viewport": {"width": 1280, "height": 720},
        "default_timeout_ms": 1000,
        "navigation_timeout_ms": 1000,
        "trace_mode": "retain-on-failure",
        "video_mode": "off",
    },
    "api": {
        "base_url": "https://api.example.test",
        "timeout_seconds": 5,
        "max_response_time_ms": 5000,
    },
    "database": {
        "enabled": True,
        "dialect": "postgresql+psycopg",
        "host": "localhost",
        "port": 5432,
        "name": "qa",
    },
    "logging": {"level": "INFO", "directory": "logs"},
    "artifacts": {
        "screenshots_dir": "screenshots",
        "traces_dir": "reports/traces",
        "videos_dir": "reports/videos",
    },
}
_ENVIRONMENTS = {
    "dev": {"ui": {"headless": False}},
    "qa": {},
    "staging": {
        "ui": {"video_mode": "retain-on-failure"},
        "api": {"max_response_time_ms": 3000},
        "database": {"enabled": False},
    },
}


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    env_dir = tmp_path / "config" / "environments"
    env_dir.mkdir(parents=True)
    (tmp_path / "config" / "config.yaml").write_text(yaml.safe_dump(_BASE_CONFIG))
    for name, content in _ENVIRONMENTS.items():
        (env_dir / f"{name}.yaml").write_text(yaml.safe_dump(content))
    return tmp_path


def _load(project: Path, environment: str):
    # No .env in the tmp project, so the developer's local secrets cannot influence results.
    return ConfigManager(environment, project_dir=project).load()


def test_deep_merge_overrides_nested_keys_without_mutating_inputs() -> None:
    base = {"ui": {"browser": "chromium", "headless": True}, "keep": 1}
    override = {"ui": {"headless": False}}

    merged = deep_merge(base, override)

    assert merged == {"ui": {"browser": "chromium", "headless": False}, "keep": 1}
    assert base["ui"]["headless"] is True


def test_available_environments(project: Path) -> None:
    assert available_environments(project) == ["dev", "qa", "staging"]


@pytest.mark.parametrize("environment", ["dev", "qa", "staging"])
def test_every_environment_file_loads(environment: str, project: Path) -> None:
    settings = _load(project, environment)

    assert settings.environment == environment
    assert settings.ui.base_url == "https://ui.example.test"
    assert settings.logging.directory == project.resolve() / "logs"


def test_environment_overrides_are_applied(project: Path) -> None:
    staging = _load(project, "staging")

    assert staging.database.enabled is False
    assert staging.api.max_response_time_ms == 3000
    assert staging.ui.video_mode == "retain-on-failure"


def test_environment_variables_take_precedence(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    monkeypatch.setenv("BROWSER", "firefox")
    monkeypatch.setenv("HEADLESS", "false")
    monkeypatch.setenv("BASE_URL", "https://example.test/")

    settings = _load(project, "qa")

    assert settings.ui.browser == "firefox"
    assert settings.ui.headless is False
    assert settings.ui.base_url == "https://example.test"


def test_unknown_environment_is_rejected(project: Path) -> None:
    with pytest.raises(ConfigurationError, match="Unknown environment 'prod'"):
        _load(project, "prod")


def test_unsupported_browser_is_rejected(monkeypatch: pytest.MonkeyPatch, project: Path) -> None:
    monkeypatch.setenv("BROWSER", "ie11")

    with pytest.raises(ConfigurationError, match="Unsupported browser"):
        _load(project, "qa")


def test_invalid_trace_mode_is_rejected(monkeypatch: pytest.MonkeyPatch, project: Path) -> None:
    monkeypatch.setenv("TRACE_MODE", "sometimes")

    with pytest.raises(ConfigurationError, match="trace_mode"):
        _load(project, "qa")


def test_secrets_are_not_exposed_in_repr(monkeypatch: pytest.MonkeyPatch, project: Path) -> None:
    monkeypatch.setenv("DB_PASSWORD", "super-secret-value")

    settings = _load(project, "qa")

    assert "super-secret-value" not in repr(settings)
