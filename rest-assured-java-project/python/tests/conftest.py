import os

import pytest
import requests

DEFAULT_BASE_URL = "https://jsonplaceholder.typicode.com/users/1"


def pytest_addoption(parser):
    parser.addoption("--base-url", action="store", default=None, help="API base URL")


@pytest.fixture(scope="session")
def base_url(request) -> str:
    # Equivalent of BaseTest's System.getProperty("baseUrl", default)
    return request.config.getoption("--base-url") or os.getenv("BASE_URL", DEFAULT_BASE_URL)


@pytest.fixture(scope="session")
def session():
    with requests.Session() as s:
        s.headers.update({"Content-Type": "application/json"})
        yield s
