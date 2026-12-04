"""SauceDemo base page: shared header and menu on top of the framework BasePage."""

from __future__ import annotations

import allure
from playwright.sync_api import Locator, Page, expect

from qa_framework.ui.base_page import BasePage as FrameworkBasePage


class BasePage(FrameworkBasePage):
    def __init__(self, page: Page) -> None:
        super().__init__(page)
        # Shared header (present on every authenticated page).
        self.page_title: Locator = page.get_by_test_id("title")
        self.cart_link: Locator = page.get_by_test_id("shopping-cart-link")
        self.cart_badge: Locator = page.get_by_test_id("shopping-cart-badge")
        self.menu_button: Locator = page.get_by_role("button", name="Open Menu")
        self.logout_link: Locator = page.get_by_test_id("logout-sidebar-link")

    def expect_cart_count(self, count: int) -> None:
        if count == 0:
            expect(self.cart_badge).to_be_hidden()
        else:
            expect(self.cart_badge).to_have_text(str(count))

    def go_to_cart(self) -> None:
        with allure.step("Open shopping cart"):
            self.cart_link.click()

    def logout(self) -> None:
        with allure.step("Log out"):
            self.menu_button.click()
            self.logout_link.click()
