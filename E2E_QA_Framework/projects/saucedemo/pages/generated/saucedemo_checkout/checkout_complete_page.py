"""CheckoutCompletePage: page object for /checkout-complete.html.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class CheckoutCompletePage(BasePage):
    PATH = "/checkout-complete.html"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.complete_header_heading = page.get_by_test_id("complete-header")
