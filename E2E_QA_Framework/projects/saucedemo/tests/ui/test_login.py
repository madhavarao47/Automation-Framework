"""UI: authentication scenarios."""

from __future__ import annotations

from typing import Any

import allure
import pytest

from pages.login_page import LoginPage
from pages.products_page import ProductsPage
from qa_framework.core.settings import Credentials
from qa_framework.utilities.data_reader import case_ids, read_dataset, read_json

INVALID_LOGINS = read_dataset("ui_data/login.json", "invalid")


@allure.feature("Authentication")
@pytest.mark.smoke
def test_valid_user_can_log_in_and_out(login_page: LoginPage, ui_credentials: Credentials) -> None:
    login_page.open()
    login_page.login_with(ui_credentials)

    products = ProductsPage(login_page.page)
    products.expect_loaded()

    products.logout()
    login_page.expect_loaded()


@allure.feature("Authentication")
@pytest.mark.negative
@pytest.mark.parametrize("case", INVALID_LOGINS, ids=case_ids(INVALID_LOGINS))
def test_invalid_login_shows_error(login_page: LoginPage, case: dict[str, Any]) -> None:
    login_page.open()
    login_page.login(case["username"], case["password"])

    login_page.expect_error(case["error"])
    login_page.expect_loaded()


@allure.feature("Authentication")
@pytest.mark.negative
def test_locked_out_user_is_rejected(login_page: LoginPage, ui_credentials: Credentials) -> None:
    locked = read_json("ui_data/login.json")["locked_out"]

    login_page.open()
    login_page.login(locked["username"], ui_credentials.password)

    login_page.expect_error(locked["error"])


@allure.feature("Authentication")
@pytest.mark.negative
def test_protected_page_requires_login(login_page: LoginPage) -> None:
    ProductsPage(login_page.page).open()

    login_page.expect_error("You can only access '/inventory.html' when you are logged in.")
