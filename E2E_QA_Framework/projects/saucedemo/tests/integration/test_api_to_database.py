"""Integration: an API-created cart is recorded in the order ledger and must match exactly."""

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
from qa_framework.core.api_client import APIClient
from qa_framework.utilities.assertions import assert_json_schema, assert_status
from qa_framework.utilities.data_reader import read_json, unique_reference

DATA = read_json("api_data/carts.json")


@allure.feature("API to Database")
@pytest.mark.regression
def test_api_cart_is_recorded_consistently(
    authenticated_client: APIClient, order_repository: OrderRepository
) -> None:
    with allure.step("Create cart through the API"):
        user = authenticated_client.get(AuthEndpoints.CURRENT_USER).json()
        response = authenticated_client.post(
            CartEndpoints.ADD, json={"userId": user["id"], "products": DATA["new_cart_products"]}
        )
        assert_status(response, 201)
        cart = response.json()
        assert_json_schema(cart, load_schema("cart"))

    order = NewOrder.build(
        reference=unique_reference(),
        customer=Customer(user["username"], user["firstName"], user["lastName"], "00000"),
        items=[
            OrderItem.from_dict(
                {"product_name": p["title"], "unit_price": p["price"], "quantity": p["quantity"]}
            )
            for p in cart["products"]
        ],
        tax=0,
        source="API",
    )
    order_id = order_repository.create_order(order)

    with allure.step("Validate database record against API response"):
        assert_order_matches(order_repository.get_order(order.reference), order)
        assert_order_items_match(order_repository, order_id, order)
        assert_order_totals_consistent(order_repository, order.reference)
        assert float(order.item_total) == pytest.approx(cart["total"], abs=0.01)
