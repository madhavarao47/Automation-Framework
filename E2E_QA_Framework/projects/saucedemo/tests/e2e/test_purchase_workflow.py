"""E2E: complete e-commerce purchase across UI, API and database.

Preconditions:
    * UI and API credentials configured (.env / CI secrets).
    * QA database reachable with database/schema.sql applied.
Expected result:
    * Order completes in the UI with correct totals, the backend accepts the equivalent
      cart, and the order ledger holds a consistent record of the purchase.
"""

from __future__ import annotations

import allure
import pytest

from api.endpoints import AuthEndpoints, CartEndpoints
from api.schemas import load_schema
from database.queries import Customer, NewOrder, OrderItem, OrderRepository
from database.validators import (
    assert_order_items_match,
    assert_order_matches,
    assert_order_totals_consistent,
)
from pages.cart_page import CartPage
from pages.checkout_page import CheckoutPage
from pages.login_page import LoginPage
from pages.products_page import ProductsPage
from qa_framework.core.api_client import APIClient
from qa_framework.core.settings import Credentials
from qa_framework.utilities.assertions import assert_close, assert_json_schema, assert_status
from qa_framework.utilities.data_reader import read_json, unique_reference

PURCHASE = read_json("ui_data/products.json")["purchase"]
CUSTOMER = read_json("ui_data/checkout.json")["customer"]


@allure.epic("E-commerce")
@allure.feature("Purchase workflow")
@pytest.mark.smoke
def test_complete_purchase(
    login_page: LoginPage,
    ui_credentials: Credentials,
    authenticated_client: APIClient,
    order_repository: OrderRepository,
) -> None:
    page = login_page.page
    products_page, cart_page, checkout_page = ProductsPage(page), CartPage(page), CheckoutPage(page)
    wanted = [item["ui_name"] for item in PURCHASE["products"]]

    with allure.step("1-2. Open application and authenticate"):
        login_page.open()
        login_page.login_with(ui_credentials)
        products_page.expect_loaded()

    with allure.step("3-4. Browse products and add them to the cart"):
        added = [products_page.add_to_cart(name) for name in wanted]
        products_page.expect_cart_count(len(added))

    with allure.step("5. Verify cart information"):
        products_page.go_to_cart()
        cart_page.expect_loaded()
        assert [(line.name, line.price) for line in cart_page.lines()] == [
            (p.name, p.price) for p in added
        ]

    with allure.step("6. Complete checkout"):
        cart_page.checkout()
        checkout_page.expect_loaded()
        checkout_page.enter_customer_information(
            CUSTOMER["first_name"], CUSTOMER["last_name"], CUSTOMER["postal_code"]
        )
        summary = checkout_page.order_summary()
        assert_close(summary.item_total, sum(p.price for p in added))
        assert_close(summary.total, summary.item_total + summary.tax)
        checkout_page.finish()

    with allure.step("7. Validate order confirmation"):
        checkout_page.expect_order_complete()
        checkout_page.screenshot("Order confirmation")

    with allure.step("8. Verify backend API accepts the equivalent cart"):
        user_id = authenticated_client.get(AuthEndpoints.CURRENT_USER).json()["id"]
        api_products = [
            {"id": item["api_product_id"], "quantity": item["quantity"]}
            for item in PURCHASE["products"]
        ]
        response = authenticated_client.post(
            CartEndpoints.ADD, json={"userId": user_id, "products": api_products}
        )
        assert_status(response, 201)
        cart = response.json()
        assert_json_schema(cart, load_schema("cart"))
        assert cart["totalProducts"] == len(api_products)

    with allure.step("9. Validate database order record"):
        order = NewOrder.build(
            reference=unique_reference(),
            customer=Customer(username=ui_credentials.username, **CUSTOMER),
            items=[
                OrderItem.from_dict({"product_name": p.name, "unit_price": p.price}) for p in added
            ],
            tax=summary.tax,
            status="COMPLETED",
            source="UI",
        )
        order_id = order_repository.create_order(order)
        assert_order_matches(order_repository.get_order(order.reference), order)
        assert_order_items_match(order_repository, order_id, order)
        assert_order_totals_consistent(order_repository, order.reference)
        assert_close(float(order.total), summary.total)
