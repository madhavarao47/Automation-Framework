"""UI: cart contents and checkout form validation."""

from __future__ import annotations

from typing import Any

import allure
import pytest

from pages.cart_page import CartPage
from pages.checkout_page import CheckoutPage
from pages.products_page import ProductsPage
from qa_framework.utilities.data_reader import case_ids, read_dataset, read_json

PRODUCT_DATA = read_json("ui_data/products.json")
MISSING_FIELDS = read_dataset("ui_data/checkout.json", "missing_fields")


@allure.feature("Cart")
@pytest.mark.regression
def test_cart_shows_selected_products(products_page: ProductsPage, cart_page: CartPage) -> None:
    added = [products_page.add_to_cart(name) for name in PRODUCT_DATA["cart_products"]]

    products_page.go_to_cart()
    cart_page.expect_loaded()

    lines = cart_page.lines()
    assert [(line.name, line.price, line.quantity) for line in lines] == [
        (product.name, product.price, 1) for product in added
    ]


@allure.feature("Cart")
@pytest.mark.regression
def test_item_removed_from_cart_page(products_page: ProductsPage, cart_page: CartPage) -> None:
    first, second = PRODUCT_DATA["cart_products"]
    products_page.add_to_cart(first)
    products_page.add_to_cart(second)
    products_page.go_to_cart()

    cart_page.remove(first)

    cart_page.expect_item_count(1)
    cart_page.expect_cart_count(1)


@allure.feature("Checkout")
@pytest.mark.negative
@pytest.mark.parametrize("case", MISSING_FIELDS, ids=case_ids(MISSING_FIELDS))
def test_checkout_requires_customer_information(
    products_page: ProductsPage,
    cart_page: CartPage,
    checkout_page: CheckoutPage,
    case: dict[str, Any],
) -> None:
    products_page.add_to_cart(PRODUCT_DATA["cart_products"][0])
    products_page.go_to_cart()
    cart_page.checkout()
    checkout_page.expect_loaded()

    checkout_page.enter_customer_information(
        case["first_name"], case["last_name"], case["postal_code"]
    )

    checkout_page.expect_error(case["error"])
    checkout_page.expect_loaded()
