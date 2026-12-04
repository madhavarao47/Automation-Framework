"""LoginPage: page object for /.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class LoginPage(BasePage):
    PATH = "/"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.username_input = page.get_by_test_id("username")
        self.password_input = page.get_by_test_id("password")
        self.login_button = page.get_by_test_id("login-button")

    def fill_username(self, value: str) -> None:
        self.username_input.fill(value)

    def fill_password(self, value: str) -> None:
        self.password_input.fill(value)

    def click_login(self) -> None:
        self.login_button.click()
