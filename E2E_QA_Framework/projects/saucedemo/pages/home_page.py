"""Home (post-login landing) page: header and side-menu actions."""

from __future__ import annotations

import allure
from playwright.sync_api import Page, expect

from pages.base_page import BasePage


class HomePage(BasePage):
    PATH = "/inventory.html"
    TITLE = "Products"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.reset_app_state_link = page.get_by_test_id("reset-sidebar-link")
        self.close_menu_button = page.get_by_role("button", name="Close Menu")

    def expect_loaded(self) -> HomePage:
        expect(self.page_title).to_have_text(self.TITLE)
        return self

    def reset_app_state(self) -> None:
        with allure.step("Reset application state"):
            self.menu_button.click()
            self.reset_app_state_link.click()
            self.close_menu_button.click()
