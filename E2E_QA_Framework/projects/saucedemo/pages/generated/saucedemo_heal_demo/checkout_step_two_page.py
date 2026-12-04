"""CheckoutStepTwoPage: page object for /checkout-step-two.html.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class CheckoutStepTwoPage(BasePage):
    PATH = "/checkout-step-two.html"

    FINISH_BUTTON: ClassVar[dict] = {
        "name": "Finish",
        "candidates": [
            {"strategy": "testid", "value": "finish"},
            {"strategy": "role", "value": "button", "name": "Finish"},
            {"strategy": "text", "value": "Finish"},
            {"strategy": "css", "value": "#finish"},
            {"strategy": "css", "value": 'button[name="finish"]'},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["btn", "btn_action", "btn_medium", "cart_button"],
            "href": "",
            "id": "finish",
            "label": "",
            "name": "finish",
            "placeholder": "",
            "role": "button",
            "tag": "button",
            "testid": "finish",
            "text": "Finish",
            "type": "",
        },
    }

    @property
    def finish_button(self) -> Locator:
        return healed(self.page, self.FINISH_BUTTON)

    def click_finish(self) -> None:
        self.finish_button.click()
