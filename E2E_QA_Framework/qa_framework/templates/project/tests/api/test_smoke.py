"""API smoke test: the API base URL answers without a server error."""

import pytest

from qa_framework.core.api_client import APIClient
from qa_framework.core.settings import Settings
from qa_framework.utilities.assertions import assert_response_time


@pytest.mark.smoke
def test_api_is_reachable(api_client: APIClient, settings: Settings) -> None:
    response = api_client.get("/")

    assert response.status_code < 500, f"API returned HTTP {response.status_code}"
    assert_response_time(response, settings.api.max_response_time_ms)
