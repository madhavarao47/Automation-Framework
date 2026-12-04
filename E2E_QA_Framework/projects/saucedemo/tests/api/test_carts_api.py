"""API: carts for the authenticated user."""

from __future__ import annotations

import allure
import pytest

from api.endpoints import AuthEndpoints, CartEndpoints
from api.schemas import load_schema
from qa_framework.core.api_client import APIClient
from qa_framework.utilities.assertions import assert_json_schema, assert_status
from qa_framework.utilities.data_reader import read_json

DATA = read_json("api_data/carts.json")


@allure.feature("API Carts")
@pytest.mark.smoke
def test_get_cart_by_id(api_client: APIClient) -> None:
    response = api_client.get(CartEndpoints.by_id(DATA["existing_cart_id"]))

    assert_status(response, 200)
    assert_json_schema(response.json(), load_schema("cart"))


@allure.feature("API Carts")
@pytest.mark.regression
def test_add_cart_for_authenticated_user(authenticated_client: APIClient) -> None:
    user_id = authenticated_client.get(AuthEndpoints.CURRENT_USER).json()["id"]
    products = DATA["new_cart_products"]

    response = authenticated_client.post(
        CartEndpoints.ADD, json={"userId": user_id, "products": products}
    )

    assert_status(response, 201)
    cart = response.json()
    assert_json_schema(cart, load_schema("cart"))
    assert cart["userId"] == user_id
    assert cart["totalProducts"] == len(products)
    assert cart["totalQuantity"] == sum(p["quantity"] for p in products)
    for line in cart["products"]:
        assert line["total"] == pytest.approx(line["price"] * line["quantity"], abs=0.01)


@allure.feature("API Carts")
@pytest.mark.regression
def test_carts_of_user(authenticated_client: APIClient) -> None:
    user_id = authenticated_client.get(AuthEndpoints.CURRENT_USER).json()["id"]

    response = authenticated_client.get(CartEndpoints.by_user(user_id))

    assert_status(response, 200)
    for cart in response.json()["carts"]:
        assert_json_schema(cart, load_schema("cart"))
        assert cart["userId"] == user_id


@allure.feature("API Carts")
@pytest.mark.regression
def test_update_cart(api_client: APIClient) -> None:
    response = api_client.put(CartEndpoints.by_id(DATA["existing_cart_id"]), json=DATA["update"])

    assert_status(response, 200)
    assert_json_schema(response.json(), load_schema("cart"))


@allure.feature("API Carts")
@pytest.mark.negative
def test_add_cart_without_user_is_rejected(api_client: APIClient) -> None:
    response = api_client.post(CartEndpoints.ADD, json={"products": DATA["new_cart_products"]})

    assert_status(response, 400)
    assert_json_schema(response.json(), load_schema("error"))
