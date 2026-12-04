"""Reusable HTTP client with retries, timing, masked logging and Allure evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from requests.structures import CaseInsensitiveDict
from urllib3.util.retry import Retry

from qa_framework.core import evidence
from qa_framework.core.exceptions import APIClientError
from qa_framework.core.logger import get_logger
from qa_framework.core.settings import APISettings

logger = get_logger(__name__)

_SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key"}


@dataclass(frozen=True)
class APIResponse:
    """Thin, immutable view over ``requests.Response`` with timing information."""

    raw: requests.Response
    elapsed_ms: float

    @property
    def status_code(self) -> int:
        return self.raw.status_code

    @property
    def headers(self) -> CaseInsensitiveDict:
        return self.raw.headers

    @property
    def text(self) -> str:
        return self.raw.text

    def json(self) -> Any:
        try:
            return self.raw.json()
        except ValueError as exc:
            raise APIClientError(
                f"Response is not valid JSON (status {self.status_code}): {self.text[:200]}"
            ) from exc


class APIClient:
    """Session-based client bound to a base URL. One instance per test session/worker."""

    def __init__(self, settings: APISettings) -> None:
        self._settings = settings
        self.base_url = settings.base_url
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self.session.verify = settings.verify_ssl

        # Retries only cover idempotent methods and transient gateway errors,
        # so genuine application defects are never masked.
        retry = Retry(
            total=settings.retry.total,
            backoff_factor=settings.retry.backoff_factor,
            status_forcelist=settings.retry.status_forcelist,
            allowed_methods=frozenset({"GET", "PUT", "DELETE", "HEAD", "OPTIONS"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    # -- authentication -------------------------------------------------
    def set_bearer_token(self, token: str) -> None:
        self.session.headers["Authorization"] = f"Bearer {token}"

    def clear_auth(self) -> None:
        self.session.headers.pop("Authorization", None)

    # -- HTTP verbs -----------------------------------------------------
    def get(self, path: str, **kwargs: Any) -> APIResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> APIResponse:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> APIResponse:
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> APIResponse:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> APIResponse:
        return self.request("DELETE", path, **kwargs)

    def request(self, method: str, path: str, **kwargs: Any) -> APIResponse:
        url = self._url(path)
        kwargs.setdefault("timeout", self._settings.timeout_seconds)
        logger.info("%s %s", method, url)
        try:
            raw = self.session.request(method, url, **kwargs)
        except requests.RequestException as exc:
            raise APIClientError(f"{method} {url} failed: {exc}") from exc

        response = APIResponse(raw=raw, elapsed_ms=raw.elapsed.total_seconds() * 1000)
        logger.info("%s %s -> %s in %.0f ms", method, url, raw.status_code, response.elapsed_ms)
        self._attach_evidence(method, url, kwargs, response)
        return response

    def close(self) -> None:
        self.session.close()

    # -- internals ------------------------------------------------------
    def _url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    @staticmethod
    def _safe_headers(headers: Any) -> dict[str, str]:
        return {
            k: "***" if k.lower() in _SENSITIVE_HEADERS else v for k, v in dict(headers).items()
        }

    def _attach_evidence(
        self, method: str, url: str, kwargs: dict[str, Any], response: APIResponse
    ) -> None:
        request_evidence = {
            "method": method,
            "url": url,
            "headers": self._safe_headers(response.raw.request.headers),
            "params": kwargs.get("params"),
            "json": kwargs.get("json"),
        }
        try:
            body: Any = response.raw.json()
        except ValueError:
            body = response.text[:5000]
        response_evidence = {
            "status_code": response.status_code,
            "elapsed_ms": round(response.elapsed_ms, 1),
            "headers": self._safe_headers(response.headers),
            "body": body,
        }
        evidence.attach_json(f"Request: {method} {url}", request_evidence)
        evidence.attach_json(f"Response: {response.status_code}", response_evidence)
