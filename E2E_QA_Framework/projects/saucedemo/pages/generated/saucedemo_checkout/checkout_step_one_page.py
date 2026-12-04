"""CheckoutStepOnePage: page object for /checkout-step-one.html.

Generated from recording saucedemo_checkout.
"""

from playwright.sync_api import Page

from qa_framework.ui.base_page import BasePage


class CheckoutStepOnePage(BasePage):
    PATH = "/checkout-step-one.html"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.first_name_input = page.get_by_test_id("firstName")
        self.last_name_input = page.get_by_test_id("lastName")
        self.postal_code_input = page.get_by_test_id("postalCode")
        self.continue_button = page.get_by_test_id("continue")

    def fill_first_name(self, value: str) -> None:
        self.first_name_input.fill(value)

    def fill_last_name(self, value: str) -> None:
        self.last_name_input.fill(value)

    def fill_postal_code(self, value: str) -> None:
        self.postal_code_input.fill(value)

    def click_continue(self) -> None:
        self.continue_button.click()
