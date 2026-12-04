"""LoginPage: page object for /.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class LoginPage(BasePage):
    PATH = "/"

    USERNAME_INPUT: ClassVar[dict] = {
        "name": "Username",
        "candidates": [
            {"strategy": "role", "value": "textbox", "name": "Username"},
            {"strategy": "testid", "value": "user-name-OLD"},
            {"strategy": "placeholder", "value": "Username"},
            {"strategy": "css", "value": "#user-name"},
            {"strategy": "css", "value": 'input[name="user-name"]'},
        ],
        "fingerprint": {
            "aria": "Username",
            "classes": ["input_error", "form_input"],
            "href": "",
            "id": "user-name",
            "label": "",
            "name": "user-name",
            "placeholder": "Username",
            "role": "textbox",
            "tag": "input",
            "testid": "username",
            "text": "",
            "type": "text",
        },
    }
    PASSWORD_INPUT: ClassVar[dict] = {
        "name": "Password",
        "candidates": [
            {"strategy": "testid", "value": "password"},
            {"strategy": "placeholder", "value": "Password"},
            {"strategy": "css", "value": "#password"},
            {"strategy": "css", "value": 'input[name="password"]'},
        ],
        "fingerprint": {
            "aria": "Password",
            "classes": ["input_error", "form_input"],
            "href": "",
            "id": "password",
            "label": "",
            "name": "password",
            "placeholder": "Password",
            "role": "",
            "tag": "input",
            "testid": "password",
            "text": "",
            "type": "password",
        },
    }
    BTN_LOGIN_OLD_BUTTON: ClassVar[dict] = {
        "name": "Login",
        "candidates": [
            {"strategy": "testid", "value": "btn-login-OLD"},
            {"strategy": "role", "value": "button", "name": "Login"},
            {"strategy": "css", "value": "#login-button"},
            {"strategy": "css", "value": 'input[name="login-button"]'},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["submit-button", "btn_action"],
            "href": "",
            "id": "login-button",
            "label": "",
            "name": "login-button",
            "placeholder": "",
            "role": "button",
            "tag": "input",
            "testid": "login-button",
            "text": "Login",
            "type": "submit",
        },
    }

    @property
    def username_input(self) -> Locator:
        return healed(self.page, self.USERNAME_INPUT)

    @property
    def password_input(self) -> Locator:
        return healed(self.page, self.PASSWORD_INPUT)

    @property
    def btn_login_old_button(self) -> Locator:
        return healed(self.page, self.BTN_LOGIN_OLD_BUTTON)

    def fill_username(self, value: str) -> None:
        self.username_input.fill(value)

    def fill_password(self, value: str) -> None:
        self.password_input.fill(value)

    def click_btn_login_old(self) -> None:
        self.btn_login_old_button.click()
