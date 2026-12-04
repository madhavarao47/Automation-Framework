"""CartPage: page object for /cart.html.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class CartPage(BasePage):
    PATH = "/cart.html"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.inventory_item_name_element = page.get_by_test_id("inventory-item-name")
        self.checkout_button = page.get_by_test_id("checkout")

    def click_checkout(self) -> None:
        self.checkout_button.click()
