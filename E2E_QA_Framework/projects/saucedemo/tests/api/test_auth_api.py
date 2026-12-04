"""API: authentication, token handling and error responses."""

from __future__ import annotations

from typing import Any

import allure
import pytest

from api.authentication import AuthenticationService
from api.endpoints import AuthEndpoints
from api.schemas import load_schema
from qa_framework.core.api_client import APIClient
from qa_framework.core.settings import Credentials, Settings
from qa_framework.utilities.assertions import (
    assert_header,
    assert_json_schema,
    assert_response_time,
    assert_status,
)
from qa_framework.utilities.data_reader import case_ids, read_dataset

INVALID_LOGINS = read_dataset("api_data/auth.json", "invalid_logins")


@allure.feature("API Authentication")
@pytest.mark.smoke
def test_login_returns_tokens_and_profile(
    api_client: APIClient, api_credentials: Credentials, settings: Settings
) -> None:
    credentials = api_credentials

    response = AuthenticationService(api_client).request_token(
        credentials.username, credentials.password
    )

    assert_status(response, 200)
    assert_header(response, "Content-Type", "application/json")
    assert_response_time(response, settings.api.max_response_time_ms)
    body = response.json()
    assert body["username"] == credentials.username
    assert body["accessToken"]
    assert body["refreshToken"]


@allure.feature("API Authentication")
@pytest.mark.smoke
def test_current_user_with_valid_token(authenticated_client: APIClient, settings: Settings) -> None:
    response = authenticated_client.get(AuthEndpoints.CURRENT_USER)

    assert_status(response, 200)
    assert_json_schema(response.json(), load_schema("user"))
    assert response.json()["username"] == settings.api.credentials.username


@allure.feature("API Authentication")
@pytest.mark.regression
@pytest.mark.xfail(
    reason="Known defect in the DummyJSON demo API: /auth/me returns the user's password",
    strict=True,
)
def test_current_user_does_not_expose_password(authenticated_client: APIClient) -> None:
    response = authenticated_client.get(AuthEndpoints.CURRENT_USER)

    assert_status(response, 200)
    assert "password" not in response.json(), "Profile response exposes the password field"


@allure.feature("API Authentication")
@pytest.mark.negative
@pytest.mark.parametrize("case", INVALID_LOGINS, ids=case_ids(INVALID_LOGINS))
def test_invalid_login_is_rejected(api_client: APIClient, case: dict[str, Any]) -> None:
    response = AuthenticationService(api_client).request_token(case["username"], case["password"])

    assert_status(response, case["status"])
    assert_json_schema(response.json(), load_schema("error"))
    assert "accessToken" not in response.json()


@allure.feature("API Authentication")
@pytest.mark.negative
def test_current_user_requires_token(api_client: APIClient) -> None:
    response = api_client.get(AuthEndpoints.CURRENT_USER)

    assert_status(response, 401)
    assert_json_schema(response.json(), load_schema("error"))


@allure.feature("API Authentication")
@pytest.mark.negative
def test_current_user_rejects_invalid_token(api_client: APIClient) -> None:
    response = api_client.get(
        AuthEndpoints.CURRENT_USER, headers={"Authorization": "Bearer not-a-valid-token"}
    )

    assert_status(response, (401, 403, 500))
    assert_json_schema(response.json(), load_schema("error"))
