"""UI smoke test: the application home page loads."""

import pytest
from playwright.sync_api import Page


@pytest.mark.smoke
def test_home_page_loads(page: Page) -> None:
    response = page.goto("/")

    assert response is not None
    assert response.ok, f"Home page returned HTTP {response.status}"
