"""SauceDemo project fixtures. Generic fixtures come from the shared qa_framework plugin."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page

from api.authentication import AuthenticationService
from database.queries import OrderRepository
from pages.cart_page import CartPage
from pages.checkout_page import CheckoutPage
from pages.login_page import LoginPage
from pages.products_page import ProductsPage
from qa_framework.core.api_client import APIClient
from qa_framework.core.database_manager import DatabaseManager
from qa_framework.core.settings import Credentials, Settings

pytest_plugins = ["qa_framework.pytest_plugin"]


# --------------------------------------------------------------------------- UI
@pytest.fixture
def login_page(page: Page) -> LoginPage:
    return LoginPage(page)


@pytest.fixture
def products_page(login_page: LoginPage, ui_credentials: Credentials) -> ProductsPage:
    """Precondition: an authenticated user on the product listing."""
    login_page.open()
    login_page.login_with(ui_credentials)
    products = ProductsPage(login_page.page)
    products.expect_loaded()
    return products


@pytest.fixture
def cart_page(page: Page) -> CartPage:
    return CartPage(page)


@pytest.fixture
def checkout_page(page: Page) -> CheckoutPage:
    return CheckoutPage(page)


# --------------------------------------------------------------------------- API
@pytest.fixture
def authenticated_client(settings: Settings, api_credentials: Credentials) -> Iterator[APIClient]:
    """Dedicated client per test so tokens are never shared between tests or workers."""
    client = APIClient(settings.api)
    try:
        AuthenticationService(client).login(api_credentials)
        yield client
    finally:
        client.close()


# --------------------------------------------------------------------------- database
@pytest.fixture
def order_repository(db: DatabaseManager) -> Iterator[OrderRepository]:
    """Rows created through this repository are deleted after the test, pass or fail."""
    repository = OrderRepository(db)
    yield repository
    repository.cleanup()
