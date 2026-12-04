"""Shared PyTest plugin. Enable in a project's conftest.py:

    pytest_plugins = ["qa_framework.pytest_plugin"]

Provides CLI options, layer markers, failure evidence and generic fixtures
(settings, browser/context/page, API client, database). Project-specific fixtures
(page objects, auth flows, repositories) stay in the project's own conftest.py.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError

from qa_framework.core import evidence
from qa_framework.core.api_client import APIClient
from qa_framework.core.browser_factory import BrowserFactory
from qa_framework.core.config_manager import get_settings
from qa_framework.core.database_manager import DatabaseManager
from qa_framework.core.exceptions import ConfigurationError, DatabaseError
from qa_framework.core.logger import configure_logging, get_logger
from qa_framework.core.settings import (
    PROJECT_DIR_ENV,
    SUPPORTED_BROWSERS,
    Credentials,
    Settings,
)
from qa_framework.utilities.data_reader import read_json

logger = get_logger(__name__)

# Folder name -> marker. Recorded scripts are UI tests.
_FOLDER_MARKERS = {
    "unit": "unit",
    "ui": "ui",
    "api": "api",
    "database": "database",
    "integration": "integration",
    "e2e": "e2e",
    "mobile": "mobile",
    "recordings": "ui",
    "recorded": "ui",
}
_REPORTS_KEY = pytest.StashKey[dict[str, pytest.TestReport]]()


# --------------------------------------------------------------------------- options/hooks
def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("qa_framework")
    group.addoption("--env", default=None, help="Target environment (overrides TEST_ENV).")
    group.addoption(
        "--browser", choices=SUPPORTED_BROWSERS, default=None, help="Overrides BROWSER."
    )
    group.addoption("--headed", action="store_true", help="Run browsers with a visible window.")


def pytest_configure(config: pytest.Config) -> None:
    # The project is the directory holding its pytest.ini; env vars propagate to xdist workers.
    os.environ.setdefault(PROJECT_DIR_ENV, str(config.rootpath))
    if config.getoption("--env"):
        os.environ["TEST_ENV"] = config.getoption("--env")
    if config.getoption("--browser"):
        os.environ["BROWSER"] = config.getoption("--browser")
    if config.getoption("--headed"):
        os.environ["HEADLESS"] = "false"

    settings = get_settings()
    configure_logging(settings.logging.level, settings.logging.directory)
    for directory in (
        settings.artifacts.screenshots_dir,
        settings.artifacts.traces_dir,
        settings.artifacts.videos_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    if not hasattr(config, "workerinput"):
        _write_allure_environment(config, settings)


def _write_allure_environment(config: pytest.Config, settings: Settings) -> None:
    allure_dir = getattr(config.option, "allure_report_dir", None)
    if not allure_dir:
        return
    path = Path(allure_dir)
    path.mkdir(parents=True, exist_ok=True)
    # Non-sensitive values only.
    properties = {
        "Project": Path(os.environ[PROJECT_DIR_ENV]).name,
        "Environment": settings.environment,
        "Browser": settings.ui.browser,
        "Headless": settings.ui.headless,
        "UI.BaseURL": settings.ui.base_url,
        "API.BaseURL": settings.api.base_url,
        "Database.Enabled": settings.database.enabled,
    }
    (path / "environment.properties").write_text(
        "\n".join(f"{k}={v}" for k, v in properties.items()), encoding="utf-8"
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Apply the layer marker (ui/api/...) from the test's folder name."""
    for item in items:
        marker = _FOLDER_MARKERS.get(Path(str(item.path)).parent.name)
        if marker:
            item.add_marker(getattr(pytest.mark, marker))


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
    report = yield
    item.stash.setdefault(_REPORTS_KEY, {})[report.when] = report
    return report


def test_failed(node: pytest.Item) -> bool:
    return any(r.failed for r in node.stash.get(_REPORTS_KEY, {}).values())


test_failed.__test__ = False  # helper, not a test


def _artifact_name(node: pytest.Item) -> str:
    return re.sub(r"[^\w.-]+", "_", node.nodeid).strip("_")[-150:]


def require_credentials(credentials: Credentials, prefix: str) -> Credentials:
    if not credentials.is_complete:
        raise ConfigurationError(
            f"{prefix}_USERNAME / {prefix}_PASSWORD are not set. "
            "Copy the project's .env.example to .env."
        )
    return credentials


# --------------------------------------------------------------------------- config / data
@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def test_data(settings: Settings) -> Callable[[str], Any]:
    """``test_data("ui_data/login.json")`` with environment-specific overrides applied."""
    return lambda relative_path: read_json(relative_path, settings.environment)


# --------------------------------------------------------------------------- UI
@pytest.fixture(scope="session")
def browser_factory(settings: Settings) -> Iterator[BrowserFactory]:
    factory = BrowserFactory(settings.ui)
    factory.start()
    yield factory
    factory.stop()


@pytest.fixture
def context(
    browser_factory: BrowserFactory, settings: Settings, request: pytest.FixtureRequest
) -> Iterator[BrowserContext]:
    """Isolated browser context per test with trace/video retention policies."""
    ui, artifacts = settings.ui, settings.artifacts
    name = _artifact_name(request.node)
    video_dir = artifacts.videos_dir / name if ui.video_mode != "off" else None

    ctx = browser_factory.new_context(video_dir=video_dir)
    if ui.trace_mode != "off":
        ctx.tracing.start(screenshots=True, snapshots=True, sources=True)

    yield ctx

    failed = test_failed(request.node)
    videos = []
    try:
        if ui.trace_mode != "off":
            if ui.trace_mode == "on" or failed:
                trace_path = artifacts.traces_dir / f"{name}.zip"
                ctx.tracing.stop(path=str(trace_path))
                evidence.attach_file("Playwright trace", trace_path)
            else:
                ctx.tracing.stop()
        videos = [p.video for p in ctx.pages if p.video]
    finally:
        ctx.close()

    keep_video = ui.video_mode == "on" or (ui.video_mode == "retain-on-failure" and failed)
    for video in videos:
        video_path = Path(video.path())
        if keep_video:
            evidence.attach_file("Video", video_path)
        else:
            video_path.unlink(missing_ok=True)


@pytest.fixture
def page(
    context: BrowserContext, settings: Settings, request: pytest.FixtureRequest
) -> Iterator[Page]:
    """Also the fixture used by scripts recorded with Playwright codegen (python-pytest)."""
    page = context.new_page()
    yield page
    if test_failed(request.node) and not page.is_closed():
        path = settings.artifacts.screenshots_dir / f"{_artifact_name(request.node)}.png"
        try:
            page.screenshot(path=str(path), full_page=True)
            evidence.attach_file("Failure screenshot", path)
        except PlaywrightError as exc:
            logger.warning("Could not capture failure screenshot: %s", exc)


@pytest.fixture(scope="session")
def ui_credentials(settings: Settings) -> Credentials:
    return require_credentials(settings.ui.credentials, "UI")


# --------------------------------------------------------------------------- API
@pytest.fixture(scope="session")
def api_credentials(settings: Settings) -> Credentials:
    return require_credentials(settings.api.credentials, "API")


@pytest.fixture
def api_client(settings: Settings) -> Iterator[APIClient]:
    """Unauthenticated client, fresh per test: cookies set by one test (e.g. a login
    response) must not authenticate the next. Never set auth on it; create a dedicated client."""
    client = APIClient(settings.api)
    yield client
    client.close()


# --------------------------------------------------------------------------- database
@pytest.fixture(scope="session")
def db(settings: Settings) -> Iterator[DatabaseManager]:
    db_settings = settings.database
    if not db_settings.enabled:
        pytest.skip(f"Database testing is disabled for environment '{settings.environment}'")
    if not db_settings.user:
        pytest.skip("DB_USER is not set; database tests require a configured database")
    manager = DatabaseManager(db_settings)
    if not manager.is_available():
        manager.dispose()
        raise DatabaseError(
            f"Database is configured but unreachable at {db_settings.host}:{db_settings.port}"
        )
    yield manager
    manager.dispose()
