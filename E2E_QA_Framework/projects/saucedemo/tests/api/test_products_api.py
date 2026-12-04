"""API: product catalogue CRUD, search, pagination and negative paths."""

from __future__ import annotations

from typing import Any

import allure
import pytest

from api.endpoints import ProductEndpoints
from api.schemas import load_schema
from qa_framework.core.api_client import APIClient
from qa_framework.core.settings import Settings
from qa_framework.utilities.assertions import (
    assert_header,
    assert_json_schema,
    assert_response_time,
    assert_status,
    assert_subset,
)
from qa_framework.utilities.data_reader import case_ids, read_json

DATA = read_json("api_data/products.json")


@allure.feature("API Products")
@pytest.mark.smoke
def test_list_products(api_client: APIClient, settings: Settings) -> None:
    response = api_client.get(ProductEndpoints.COLLECTION)

    assert_status(response, 200)
    assert_header(response, "Content-Type", "application/json")
    assert_response_time(response, settings.api.max_response_time_ms)
    assert_json_schema(response.json(), load_schema("product_list"))


@allure.feature("API Products")
@pytest.mark.regression
@pytest.mark.parametrize("case", DATA["pagination"], ids=case_ids(DATA["pagination"]))
def test_pagination(api_client: APIClient, case: dict[str, Any]) -> None:
    response = api_client.get(
        ProductEndpoints.COLLECTION, params={"limit": case["limit"], "skip": case["skip"]}
    )

    assert_status(response, 200)
    body = response.json()
    assert_json_schema(body, load_schema("product_list"))
    assert body["limit"] == case["limit"]
    assert body["skip"] == case["skip"]
    assert len(body["products"]) == case["limit"]
    assert body["products"][0]["id"] == case["skip"] + 1


@allure.feature("API Products")
@pytest.mark.smoke
def test_get_product_by_id(api_client: APIClient) -> None:
    product_id = DATA["existing_product_id"]

    response = api_client.get(ProductEndpoints.by_id(product_id))

    assert_status(response, 200)
    assert_json_schema(response.json(), load_schema("product"))
    assert response.json()["id"] == product_id


@allure.feature("API Products")
@pytest.mark.regression
def test_search_products(api_client: APIClient) -> None:
    term = DATA["search_term"]

    response = api_client.get(ProductEndpoints.SEARCH, params={"q": term})

    assert_status(response, 200)
    body = response.json()
    assert_json_schema(body, load_schema("product_list"))
    assert body["products"], f"No products found for '{term}'"


@allure.feature("API Products")
@pytest.mark.negative
@pytest.mark.parametrize("product_id", DATA["not_found_ids"])
def test_unknown_product_returns_404(api_client: APIClient, product_id: int) -> None:
    response = api_client.get(ProductEndpoints.by_id(product_id))

    assert_status(response, 404)
    assert_json_schema(response.json(), load_schema("error"))
    assert str(product_id) in response.json()["message"]


@allure.feature("API Products")
@pytest.mark.regression
def test_create_product(api_client: APIClient) -> None:
    # DummyJSON simulates writes: the response echoes the new resource without persisting it.
    response = api_client.post(ProductEndpoints.ADD, json=DATA["new_product"])

    assert_status(response, 201)
    body = response.json()
    assert_subset(DATA["new_product"], body)
    assert isinstance(body["id"], int)


@allure.feature("API Products")
@pytest.mark.regression
@pytest.mark.parametrize("method", ["put", "patch"])
def test_update_product(api_client: APIClient, method: str) -> None:
    product_id = DATA["existing_product_id"]

    response = getattr(api_client, method)(ProductEndpoints.by_id(product_id), json=DATA["update"])

    assert_status(response, 200)
    assert_subset({"id": product_id, **DATA["update"]}, response.json())


@allure.feature("API Products")
@pytest.mark.regression
def test_delete_product(api_client: APIClient) -> None:
    product_id = DATA["existing_product_id"]

    response = api_client.delete(ProductEndpoints.by_id(product_id))

    assert_status(response, 200)
    assert_subset({"id": product_id, "isDeleted": True}, response.json())
