"""Shopping cart page object."""

from __future__ import annotations

from dataclasses import dataclass

import allure
from playwright.sync_api import Page, expect

from pages.base_page import BasePage
from pages.products_page import parse_price


@dataclass(frozen=True)
class CartLine:
    name: str
    price: float
    quantity: int


class CartPage(BasePage):
    PATH = "/cart.html"
    TITLE = "Your Cart"

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.cart_items = page.get_by_test_id("inventory-item")
        self.checkout_button = page.get_by_role("button", name="Checkout")
        self.continue_shopping_button = page.get_by_role("button", name="Continue Shopping")

    def expect_loaded(self) -> CartPage:
        expect(self.page_title).to_have_text(self.TITLE)
        return self

    def lines(self) -> list[CartLine]:
        result = []
        for item in self.cart_items.all():
            result.append(
                CartLine(
                    name=item.get_by_test_id("inventory-item-name").inner_text(),
                    price=parse_price(item.get_by_test_id("inventory-item-price").inner_text()),
                    quantity=int(item.get_by_test_id("item-quantity").inner_text()),
                )
            )
        return result

    def expect_item_count(self, count: int) -> None:
        expect(self.cart_items).to_have_count(count)

    def remove(self, name: str) -> None:
        with allure.step(f"Remove '{name}' from cart page"):
            self.cart_items.filter(has_text=name).get_by_role("button", name="Remove").click()

    def checkout(self) -> None:
        with allure.step("Proceed to checkout"):
            self.checkout_button.click()

    def continue_shopping(self) -> None:
        self.continue_shopping_button.click()
