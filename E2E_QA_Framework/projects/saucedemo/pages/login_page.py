"""Login page object."""

from __future__ import annotations

import allure
from playwright.sync_api import Page, expect

from pages.base_page import BasePage
from qa_framework.core.settings import Credentials


class LoginPage(BasePage):
    PATH = "/"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.username_input = page.get_by_test_id("username")
        self.password_input = page.get_by_test_id("password")
        self.login_button = page.get_by_role("button", name="Login")
        self.error_message = page.get_by_test_id("error")

    def expect_loaded(self) -> LoginPage:
        expect(self.login_button).to_be_visible()
        return self

    def login(self, username: str, password: str) -> None:
        # Username only in the step name; the password is never reported.
        with allure.step(f"Log in as '{username}'"):
            self.username_input.fill(username)
            self.password_input.fill(password)
            self.login_button.click()

    def login_with(self, credentials: Credentials) -> None:
        self.login(credentials.username, credentials.password)

    def expect_error(self, text: str) -> None:
        expect(self.error_message).to_be_visible()
        expect(self.error_message).to_contain_text(text)
