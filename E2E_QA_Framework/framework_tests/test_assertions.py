"""Unit tests for qa_framework.utilities.assertions (no external systems)."""

from __future__ import annotations

from datetime import timedelta

import pytest
import requests

from qa_framework.core.api_client import APIResponse
from qa_framework.utilities.assertions import (
    assert_close,
    assert_header,
    assert_json_schema,
    assert_response_time,
    assert_status,
    assert_subset,
)


def _response(status: int = 200, body: bytes = b"{}", elapsed_ms: float = 100) -> APIResponse:
    raw = requests.Response()
    raw.status_code = status
    raw._content = body
    raw.headers["Content-Type"] = "application/json; charset=utf-8"
    raw.elapsed = timedelta(milliseconds=elapsed_ms)
    return APIResponse(raw=raw, elapsed_ms=elapsed_ms)


def test_assert_status_accepts_single_and_multiple() -> None:
    assert_status(_response(201), 201)
    assert_status(_response(204), (200, 204))
    with pytest.raises(AssertionError, match="Expected status"):
        assert_status(_response(500), 200)


def test_assert_response_time() -> None:
    assert_response_time(_response(elapsed_ms=50), 100)
    with pytest.raises(AssertionError, match="limit is 10 ms"):
        assert_response_time(_response(elapsed_ms=50), 10)


def test_assert_header_is_case_insensitive() -> None:
    assert_header(_response(), "content-type", "APPLICATION/JSON")
    with pytest.raises(AssertionError, match="missing"):
        assert_header(_response(), "X-Request-Id", "x")


def test_assert_json_schema_reports_all_violations() -> None:
    schema = {
        "type": "object",
        "required": ["id", "name"],
        "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
    }
    assert_json_schema({"id": 1, "name": "x"}, schema)
    with pytest.raises(AssertionError, match="id: 'x' is not of type 'integer'") as exc:
        assert_json_schema({"id": "x"}, schema)
    assert "'name' is a required property" in str(exc.value)


def test_assert_json_schema_does_not_leak_payload() -> None:
    schema = {"not": {"required": ["password"]}}

    with pytest.raises(AssertionError) as exc:
        assert_json_schema({"password": "hunter2", "ssn": "123"}, schema)

    assert "hunter2" not in str(exc.value)
    assert "123" not in str(exc.value)


def test_assert_subset_and_close() -> None:
    assert_subset({"a": 1}, {"a": 1, "b": 2})
    with pytest.raises(AssertionError, match="mismatches"):
        assert_subset({"a": 2}, {"a": 1})
    assert_close(10.004, 10.0)
    with pytest.raises(AssertionError):
        assert_close(10.5, 10.0)
