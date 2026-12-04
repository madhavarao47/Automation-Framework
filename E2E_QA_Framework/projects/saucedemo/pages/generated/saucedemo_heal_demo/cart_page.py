"""CartPage: page object for /cart.html.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class CartPage(BasePage):
    PATH = "/cart.html"

    INVENTORY_ITEM_NAME_ELEMENT: ClassVar[dict] = {
        "name": "Sauce Labs Backpack",
        "candidates": [
            {"strategy": "testid", "value": "inventory-item-name"},
            {"strategy": "text", "value": "Sauce Labs Backpack"},
            {"strategy": "css", "value": "#item_4_title_link > div"},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["inventory_item_name"],
            "href": "",
            "id": "",
            "label": "",
            "name": "",
            "placeholder": "",
            "role": "",
            "tag": "div",
            "testid": "inventory-item-name",
            "text": "Sauce Labs Backpack",
            "type": "",
        },
    }
    CHECKOUT_OLD_BUTTON: ClassVar[dict] = {
        "name": "Checkout",
        "candidates": [
            {"strategy": "testid", "value": "checkout-OLD"},
            {"strategy": "role", "value": "button", "name": "Checkout"},
            {"strategy": "text", "value": "Checkout"},
            {"strategy": "css", "value": "#checkout"},
            {"strategy": "css", "value": 'button[name="checkout"]'},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["btn", "btn_action", "btn_medium", "checkout_button"],
            "href": "",
            "id": "checkout",
            "label": "",
            "name": "checkout",
            "placeholder": "",
            "role": "button",
            "tag": "button",
            "testid": "checkout",
            "text": "Checkout",
            "type": "",
        },
    }

    @property
    def inventory_item_name_element(self) -> Locator:
        return healed(self.page, self.INVENTORY_ITEM_NAME_ELEMENT)

    @property
    def checkout_old_button(self) -> Locator:
        return healed(self.page, self.CHECKOUT_OLD_BUTTON)

    def click_checkout_old(self) -> None:
        self.checkout_old_button.click()
