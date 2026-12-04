"""InventoryPage: page object for /inventory.html.

Generated from recording saucedemo_heal_demo.
"""

from typing import ClassVar

from playwright.sync_api import Locator

from qa_framework.ui.base_page import BasePage
from qa_framework.ui.healing import healed


class InventoryPage(BasePage):
    PATH = "/inventory.html"

    TITLE_ELEMENT: ClassVar[dict] = {
        "name": "Products",
        "candidates": [
            {"strategy": "testid", "value": "title"},
            {"strategy": "text", "value": "Products"},
            {"strategy": "css", "value": "#header_container > div:nth-of-type(2) > span"},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["title"],
            "href": "",
            "id": "",
            "label": "",
            "name": "",
            "placeholder": "",
            "role": "",
            "tag": "span",
            "testid": "title",
            "text": "Products",
            "type": "",
        },
    }
    ADD_TO_CART_SAUCE_LABS_BACKPACK_BUTTON: ClassVar[dict] = {
        "name": "Add to cart",
        "candidates": [
            {"strategy": "testid", "value": "add-to-cart-sauce-labs-backpack"},
            {"strategy": "role", "value": "button", "name": "Add to cart"},
            {"strategy": "text", "value": "Add to cart"},
            {"strategy": "css", "value": "#add-to-cart-sauce-labs-backpack"},
            {"strategy": "css", "value": 'button[name="add-to-cart-sauce-labs-backpack"]'},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["btn", "btn_primary", "btn_small", "btn_inventory"],
            "href": "",
            "id": "add-to-cart-sauce-labs-backpack",
            "label": "",
            "name": "add-to-cart-sauce-labs-backpack",
            "placeholder": "",
            "role": "button",
            "tag": "button",
            "testid": "add-to-cart-sauce-labs-backpack",
            "text": "Add to cart",
            "type": "",
        },
    }
    SHOPPING_CART_BADGE_ELEMENT: ClassVar[dict] = {
        "name": "1",
        "candidates": [
            {"strategy": "testid", "value": "shopping-cart-badge"},
            {"strategy": "text", "value": "1"},
            {"strategy": "css", "value": "#shopping_cart_container > a > span"},
        ],
        "fingerprint": {
            "aria": "",
            "classes": ["shopping_cart_badge"],
            "href": "",
            "id": "",
            "label": "",
            "name": "",
            "placeholder": "",
            "role": "",
            "tag": "span",
            "testid": "shopping-cart-badge",
            "text": "1",
            "type": "",
        },
    }
    SHOPPING_CART_LINK_BUTTON: ClassVar[dict] = {
        "name": "Cart, 1 items",
        "candidates": [
            {"strategy": "testid", "value": "shopping-cart-link"},
            {"strategy": "role", "value": "button", "name": "Cart, 1 items"},
            {"strategy": "text", "value": "1"},
            {"strategy": "css", "value": "#shopping_cart_container > a"},
        ],
        "fingerprint": {
            "aria": "Cart, 1 items",
            "classes": ["shopping_cart_link"],
            "href": "",
            "id": "",
            "label": "",
            "name": "",
            "placeholder": "",
            "role": "button",
            "tag": "a",
            "testid": "shopping-cart-link",
            "text": "1",
            "type": "",
        },
    }

    @property
    def title_element(self) -> Locator:
        return healed(self.page, self.TITLE_ELEMENT)

    @property
    def add_to_cart_sauce_labs_backpack_button(self) -> Locator:
        return healed(self.page, self.ADD_TO_CART_SAUCE_LABS_BACKPACK_BUTTON)

    @property
    def shopping_cart_badge_element(self) -> Locator:
        return healed(self.page, self.SHOPPING_CART_BADGE_ELEMENT)

    @property
    def shopping_cart_link_button(self) -> Locator:
        return healed(self.page, self.SHOPPING_CART_LINK_BUTTON)

    def click_add_to_cart_sauce_labs_backpack(self) -> None:
        self.add_to_cart_sauce_labs_backpack_button.click()

    def click_shopping_cart_link(self) -> None:
        self.shopping_cart_link_button.click()
