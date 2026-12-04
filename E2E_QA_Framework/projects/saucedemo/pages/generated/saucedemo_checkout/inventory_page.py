"""InventoryPage: page object for /inventory.html.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class InventoryPage(BasePage):
    PATH = "/inventory.html"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.title_element = page.get_by_test_id("title")
        self.add_to_cart_sauce_labs_backpack_button = page.get_by_test_id(
            "add-to-cart-sauce-labs-backpack"
        )
        self.shopping_cart_badge_element = page.get_by_test_id("shopping-cart-badge")
        self.shopping_cart_link_button = page.get_by_test_id("shopping-cart-link")

    def click_add_to_cart_sauce_labs_backpack(self) -> None:
        self.add_to_cart_sauce_labs_backpack_button.click()

    def click_shopping_cart_link(self) -> None:
        self.shopping_cart_link_button.click()
