"""CheckoutStepOnePage: page object for /checkout-step-one.html.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class CheckoutStepOnePage(BasePage):
    PATH = "/checkout-step-one.html"

    FIRST_NAME_INPUT: ClassVar[dict] = {
        "name": "First Name",
        "candidates": [
            {"strategy": "testid", "value": "firstName"},
            {"strategy": "role", "value": "textbox", "name": "First Name"},
            {"strategy": "placeholder", "value": "First Name"},
            {"strategy": "css", "value": "#first-name"},
            {"strategy": "css", "value": 'input[name="firstName"]'},
        ],
        "fingerprint": {
            "aria": "First Name",
            "classes": ["input_error", "form_input"],
            "href": "",
            "id": "first-name",
            "label": "",
            "name": "firstName",
            "placeholder": "First Name",
            "role": "textbox",
            "tag": "input",
            "testid": "firstName",
            "text": "",
            "type": "text",
        },
    }
    LAST_NAME_INPUT: ClassVar[dict] = {
        "name": "Last Name",
        "candidates": [
            {"strategy": "testid", "value": "lastName"},
            {"strategy": "role", "value": "textbox", "name": "Last Name"},
            {"strategy": "placeholder", "value": "Last Name"},
            {"strategy": "css", "value": "#last-name"},
            {"strategy": "css", "value": 'input[name="lastName"]'},
        ],
        "fingerprint": {
            "aria": "Last Name",
            "classes": ["input_error", "form_input"],
            "href": "",
            "id": "last-name",
            "label": "",
            "name": "lastName",
            "placeholder": "Last Name",
            "role": "textbox",
            "tag": "input",
            "testid": "lastName",
            "text": "",
            "type": "text",
        },
    }
    POSTAL_CODE_INPUT: ClassVar[dict] = {
        "name": "Zip/Postal Code",
        "candidates": [
            {"strategy": "testid", "value": "postalCode"},
            {"strategy": "role", "value": "textbox", "name": "Zip/Postal Code"},
            {"strategy": "placeholder", "value": "Zip/Postal Code"},
            {"strategy": "css", "value": "#postal-code"},
            {"strategy": "css", "value": 'input[name="postalCode"]'},
        ],
        "fingerprint": {
            "aria": "Zip/Postal Code",
            "classes": ["input_error", "form_input"],
            "href": "",
            "id": "postal-code",
            "label": "",
            "name": "postalCode",
            "placeholder": "Zip/Postal Code",
            "role": "textbox",
            "tag": "input",
            "testid": "postalCode",
            "text": "",
            "type": "text",
        },
    }
    CONTINUE_BUTTON: ClassVar[dict] = {
        "name": "Continue",
        "candidates": [
            {"strategy": "testid", "value": "continue"},
            {"strategy": "role", "value": "button", "name": "Continue"},
            {"strategy": "css", "value": "#continue"},
            {"strategy": "css", "value": 'input[name="continue"]'},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["submit-button", "btn", "btn_primary", "cart_button", "btn_action"],
            "href": "",
            "id": "continue",
            "label": "",
            "name": "continue",
            "placeholder": "",
            "role": "button",
            "tag": "input",
            "testid": "continue",
            "text": "Continue",
            "type": "submit",
        },
    }

    @property
    def first_name_input(self) -> Locator:
        return healed(self.page, self.FIRST_NAME_INPUT)

    @property
    def last_name_input(self) -> Locator:
        return healed(self.page, self.LAST_NAME_INPUT)

    @property
    def postal_code_input(self) -> Locator:
        return healed(self.page, self.POSTAL_CODE_INPUT)

    @property
    def continue_button(self) -> Locator:
        return healed(self.page, self.CONTINUE_BUTTON)

    def fill_first_name(self, value: str) -> None:
        self.first_name_input.fill(value)

    def fill_last_name(self, value: str) -> None:
        self.last_name_input.fill(value)

    def fill_postal_code(self, value: str) -> None:
        self.postal_code_input.fill(value)

    def click_continue(self) -> None:
        self.continue_button.click()
