"""API collection: get_user_by_id (1 requests).

Generated from api_collections/get_user_by_id.json. Regenerate instead of editing.
Secrets come from the project's .env (${VAR}); {{var}} values chain between steps.
"""

import allure
import pytest

from qa_framework.api.collection import json_path, json_type
from qa_framework.core.api_client import APIClient
from qa_framework.utilities.assertions import assert_response_time, assert_status


@allure.feature("API get_user_by_id")
@pytest.mark.api
def test_get_user_by_id(api_client: APIClient) -> None:
    with allure.step("1. Get User By Id"):
        headers = {"Content-Type": "application/json"}
        response = api_client.request(
            "GET", "https://jsonplaceholder.typicode.com/users/1", headers=headers
        )
        assert_status(response, [200, 201])
        assert_response_time(response, 2000)
        assert json_path(response.json(), "id") == 1
        assert json_type(json_path(response.json(), "email")) in ("string",)
