"""UI: product catalogue, sorting and cart badge."""

from __future__ import annotations

import allure
import pytest

from pages.products_page import ProductsPage
from qa_framework.utilities.data_reader import read_json

PRODUCT_DATA = read_json("ui_data/products.json")


@allure.feature("Catalogue")
@pytest.mark.smoke
def test_catalogue_lists_all_products(products_page: ProductsPage) -> None:
    names = products_page.product_names()

    assert len(names) == PRODUCT_DATA["catalog_size"]
    assert all(price > 0 for price in products_page.product_prices())


@allure.feature("Catalogue")
@pytest.mark.regression
@pytest.mark.parametrize(
    ("option", "key", "reverse"),
    [
        ("name_asc", "names", False),
        ("name_desc", "names", True),
        ("price_asc", "prices", False),
        ("price_desc", "prices", True),
    ],
)
def test_sorting(products_page: ProductsPage, option: str, key: str, reverse: bool) -> None:
    products_page.sort_by(option)

    values = products_page.product_names() if key == "names" else products_page.product_prices()
    assert values == sorted(values, reverse=reverse)


@allure.feature("Cart")
@pytest.mark.regression
def test_cart_badge_tracks_add_and_remove(products_page: ProductsPage) -> None:
    first, second = PRODUCT_DATA["cart_products"]

    products_page.add_to_cart(first)
    products_page.add_to_cart(second)
    products_page.expect_cart_count(2)

    products_page.remove_from_cart(first)
    products_page.expect_cart_count(1)
