"""Checkout flow: customer information, overview and completion."""

from __future__ import annotations

from dataclasses import dataclass

import allure
from playwright.sync_api import Page, expect

from pages.base_page import BasePage
from pages.products_page import parse_price


@dataclass(frozen=True)
class OrderSummary:
    item_total: float
    tax: float
    total: float
    payment_info: str
    shipping_info: str


class CheckoutPage(BasePage):
    PATH = "/checkout-step-one.html"
    COMPLETE_HEADER = "Thank you for your order!"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        # Step one: customer information
        self.first_name_input = page.get_by_test_id("firstName")
        self.last_name_input = page.get_by_test_id("lastName")
        self.postal_code_input = page.get_by_test_id("postalCode")
        self.continue_button = page.get_by_role("button", name="Continue")
        self.error_message = page.get_by_test_id("error")
        # Step two: overview
        self.overview_items = page.get_by_test_id("inventory-item")
        self.subtotal_label = page.get_by_test_id("subtotal-label")
        self.tax_label = page.get_by_test_id("tax-label")
        self.total_label = page.get_by_test_id("total-label")
        self.payment_info = page.get_by_test_id("payment-info-value")
        self.shipping_info = page.get_by_test_id("shipping-info-value")
        self.finish_button = page.get_by_role("button", name="Finish")
        # Complete
        self.complete_header = page.get_by_test_id("complete-header")
        self.back_home_button = page.get_by_role("button", name="Back Home")

    def expect_loaded(self) -> CheckoutPage:
        expect(self.page_title).to_have_text("Checkout: Your Information")
        return self

    def enter_customer_information(self, first_name: str, last_name: str, postal_code: str) -> None:
        with allure.step("Enter customer information"):
            self.first_name_input.fill(first_name)
            self.last_name_input.fill(last_name)
            self.postal_code_input.fill(postal_code)
            self.continue_button.click()

    def expect_error(self, text: str) -> None:
        expect(self.error_message).to_contain_text(text)

    def order_summary(self) -> OrderSummary:
        expect(self.page_title).to_have_text("Checkout: Overview")
        return OrderSummary(
            item_total=parse_price(self.subtotal_label.inner_text()),
            tax=parse_price(self.tax_label.inner_text()),
            total=parse_price(self.total_label.inner_text()),
            payment_info=self.payment_info.inner_text(),
            shipping_info=self.shipping_info.inner_text(),
        )

    def finish(self) -> None:
        with allure.step("Finish order"):
            self.finish_button.click()

    def expect_order_complete(self) -> None:
        expect(self.page_title).to_have_text("Checkout: Complete!")
        expect(self.complete_header).to_have_text(self.COMPLETE_HEADER)
