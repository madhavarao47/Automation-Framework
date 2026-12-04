"""CheckoutCompletePage: page object for /checkout-complete.html.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class CheckoutCompletePage(BasePage):
    PATH = "/checkout-complete.html"

    COMPLETE_HEADER_HEADING: ClassVar[dict] = {
        "name": "Thank you for your order!",
        "candidates": [
            {"strategy": "testid", "value": "complete-header"},
            {"strategy": "role", "value": "heading", "name": "Thank you for your order!"},
            {"strategy": "text", "value": "Thank you for your order!"},
            {"strategy": "css", "value": "#checkout_complete_container > h2"},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["complete-header"],
            "href": "",
            "id": "",
            "label": "",
            "name": "",
            "placeholder": "",
            "role": "heading",
            "tag": "h2",
            "testid": "complete-header",
            "text": "Thank you for your order!",
            "type": "",
        },
    }

    @property
    def complete_header_heading(self) -> Locator:
        return healed(self.page, self.COMPLETE_HEADER_HEADING)
