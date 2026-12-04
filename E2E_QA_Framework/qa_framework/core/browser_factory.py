"""Playwright browser lifecycle management (one browser per worker, one context per test)."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Browser, BrowserContext, Playwright, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from qa_framework.core.exceptions import BrowserError
from qa_framework.core.logger import get_logger
from qa_framework.core.settings import UISettings

logger = get_logger(__name__)


class BrowserFactory:
    """Starts Playwright, launches the configured browser and creates isolated contexts."""

    def __init__(self, settings: UISettings) -> None:
        self._settings = settings
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    @property
    def browser(self) -> Browser:
        if self._browser is None:
            raise BrowserError("Browser not started. Call start() first.")
        return self._browser

    def start(self) -> Browser:
        if self._browser is not None:
            return self._browser
        try:
            self._playwright = sync_playwright().start()
            self._playwright.selectors.set_test_id_attribute(self._settings.test_id_attribute)
            browser_type = getattr(self._playwright, self._settings.browser)
            self._browser = browser_type.launch(
                headless=self._settings.headless, slow_mo=self._settings.slow_mo_ms
            )
        except PlaywrightError as exc:
            self.stop()
            raise BrowserError(
                f"Failed to launch '{self._settings.browser}'. " "Did you run 'playwright install'?"
            ) from exc
        logger.info(
            "Launched %s %s (headless=%s)",
            self._settings.browser,
            self._browser.version,
            self._settings.headless,
        )
        return self._browser

    def new_context(self, video_dir: Path | None = None) -> BrowserContext:
        """Create a fresh, isolated context (own cookies/storage) for a single test."""
        options: dict = {
            "base_url": self._settings.base_url,
            "viewport": {
                "width": self._settings.viewport_width,
                "height": self._settings.viewport_height,
            },
            "ignore_https_errors": False,
        }
        if video_dir is not None:
            options["record_video_dir"] = str(video_dir)
            options["record_video_size"] = options["viewport"]

        context = self.browser.new_context(**options)
        context.set_default_timeout(self._settings.default_timeout_ms)
        context.set_default_navigation_timeout(self._settings.navigation_timeout_ms)
        return context

    def stop(self) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            except PlaywrightError:
                logger.warning("Browser was already closed")
            self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None
