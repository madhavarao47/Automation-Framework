"""API collection: dummyjson_products_crud (7 requests).

Generated from api_collections/dummyjson_products_crud.json. Regenerate instead of editing.
Secrets come from the project's .env (${VAR}); {{var}} values chain between steps.
"""

from typing import Any

import allure
import pytest

from qa_framework.api.collection import json_path, json_type, load_schema, resolve
from qa_framework.core.api_client import APIClient
from qa_framework.utilities.assertions import (
    assert_header,
    assert_json_schema,
    assert_response_time,
    assert_status,
)


@allure.feature("API dummyjson_products_crud")
@pytest.mark.api
def test_dummyjson_products_crud(api_client: APIClient) -> None:
    variables: dict[str, Any] = {"page_size": 5}
    with allure.step("1. Login"):
        response = api_client.request(
            "POST",
            "/auth/login",
            json=resolve(
                {"username": "${API_USERNAME}", "password": "${API_PASSWORD}", "expiresInMins": 30},
                variables,
            ),
        )
        assert_status(response, 200)
        assert_response_time(response, 5000)
        assert_header(response, "Content-Type", "application/json")
        assert json_type(json_path(response.json(), "accessToken")) in ("string",)
        variables["token"] = json_path(response.json(), "accessToken")
        variables["user_id"] = json_path(response.json(), "id")
    with allure.step("2. Current user"):
        headers = {}
        headers["Authorization"] = "Bearer " + str(resolve("{{token}}", variables))
        response = api_client.request("GET", "/auth/me", headers=headers)
        assert_status(response, 200)
        assert json_path(response.json(), "id") == resolve("{{user_id}}", variables)
        assert_json_schema(response.json(), load_schema("user"))
    with allure.step("3. List products"):
        response = api_client.request(
            "GET", "/products", params=resolve({"limit": "{{page_size}}", "skip": "0"}, variables)
        )
        assert_status(response, 200)
        assert len(json_path(response.json(), "products")) == 5
        assert_json_schema(response.json(), load_schema("product_list"))
        variables["product_id"] = json_path(response.json(), "products[0].id")
    with allure.step("4. Get product"):
        response = api_client.request("GET", resolve("/products/{{product_id}}", variables))
        assert_status(response, 200)
        assert json_path(response.json(), "id") == resolve("{{product_id}}", variables)
        assert json_type(json_path(response.json(), "price")) in ("number", "integer")
    with allure.step("5. Create product"):
        response = api_client.request(
            "POST", "/products/add", json={"title": "QA Studio product", "price": 9.99}
        )
        assert_status(response, [200, 201])
        assert json_path(response.json(), "title") == "QA Studio product"
        json_path(response.json(), "id")  # raises if the path is missing
    with allure.step("6. Update product"):
        response = api_client.request(
            "PUT",
            resolve("/products/{{product_id}}", variables),
            json={"title": "Updated by QA Studio"},
        )
        assert_status(response, 200)
        assert json_path(response.json(), "title") == "Updated by QA Studio"
    with allure.step("7. Delete product"):
        response = api_client.request("DELETE", resolve("/products/{{product_id}}", variables))
        assert_status(response, 200)
        assert json_path(response.json(), "isDeleted") is True
