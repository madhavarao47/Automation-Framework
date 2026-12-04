"""CheckoutStepTwoPage: page object for /checkout-step-two.html.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class CheckoutStepTwoPage(BasePage):
    PATH = "/checkout-step-two.html"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.finish_button = page.get_by_test_id("finish")

    def click_finish(self) -> None:
        self.finish_button.click()
