"""Generic page object base: navigation, readiness and evidence capture."""

from __future__ import annotations

import re

import allure
from playwright.sync_api import Page, expect

from qa_framework.core import evidence
from qa_framework.core.logger import get_logger


class BasePage:
    """All page objects inherit from this. ``PATH`` is relative to the configured base URL."""

    PATH: str = "/"

    def __init__(self, page: Page) -> None:
        self.page = page
        self.logger = get_logger(self.__class__.__name__)

    def open(self) -> BasePage:
        with allure.step(f"Open {self.__class__.__name__} ({self.PATH})"):
            self.page.goto(self.PATH)
        return self

    def expect_loaded(self) -> BasePage:
        """Override in subclasses with a page-specific readiness assertion."""
        expect(self.page).to_have_url(re.compile(re.escape(self.PATH)))
        return self

    def screenshot(self, name: str) -> None:
        evidence.attach_png(name, self.page.screenshot(full_page=True))
