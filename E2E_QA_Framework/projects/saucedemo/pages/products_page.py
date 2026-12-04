"""Product listing page object."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import allure
from playwright.sync_api import Locator, Page, expect

from pages.home_page import HomePage


@dataclass(frozen=True)
class Product:
    name: str
    price: float


def parse_price(text: str) -> float:
    """'$29.99' / 'Item total: $29.99' -> 29.99"""
    return float(text.rsplit("$", 1)[-1].strip())


class ProductsPage(HomePage):
    SORT_OPTIONS: ClassVar[dict[str, str]] = {
        "name_asc": "az",
        "name_desc": "za",
        "price_asc": "lohi",
        "price_desc": "hilo",
    }

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.items = page.get_by_test_id("inventory-item")
        self.item_names = page.get_by_test_id("inventory-item-name")
        self.item_prices = page.get_by_test_id("inventory-item-price")
        self.sort_select = page.get_by_test_id("product-sort-container")

    def _item(self, name: str) -> Locator:
        name_locator = self.page.get_by_test_id("inventory-item-name").get_by_text(name, exact=True)
        return self.items.filter(has=name_locator)

    def product_names(self) -> list[str]:
        expect(self.items.first).to_be_visible()
        return self.item_names.all_inner_texts()

    def product_prices(self) -> list[float]:
        expect(self.items.first).to_be_visible()
        return [parse_price(text) for text in self.item_prices.all_inner_texts()]

    def get_product(self, name: str) -> Product:
        item = self._item(name)
        expect(item).to_have_count(1)
        price = parse_price(item.get_by_test_id("inventory-item-price").inner_text())
        return Product(name=name, price=price)

    def add_to_cart(self, name: str) -> Product:
        with allure.step(f"Add '{name}' to cart"):
            product = self.get_product(name)
            item = self._item(name)
            item.get_by_role("button", name="Add to cart").click()
            expect(item.get_by_role("button", name="Remove")).to_be_visible()
            return product

    def remove_from_cart(self, name: str) -> None:
        with allure.step(f"Remove '{name}' from cart"):
            item = self._item(name)
            item.get_by_role("button", name="Remove").click()
            expect(item.get_by_role("button", name="Add to cart")).to_be_visible()

    def sort_by(self, option: str) -> None:
        if option not in self.SORT_OPTIONS:
            raise ValueError(f"Unknown sort option '{option}'. Use {list(self.SORT_OPTIONS)}")
        with allure.step(f"Sort products by {option}"):
            self.sort_select.select_option(self.SORT_OPTIONS[option])
