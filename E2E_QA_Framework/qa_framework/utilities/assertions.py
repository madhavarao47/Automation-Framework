"""Reusable assertion helpers with descriptive failure messages."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from jsonschema import Draft202012Validator, ValidationError

from qa_framework.core.api_client import APIResponse
from qa_framework.core.logger import mask_sensitive


def assert_status(response: APIResponse, expected: int | Iterable[int]) -> None:
    allowed = {expected} if isinstance(expected, int) else set(expected)
    assert response.status_code in allowed, (
        f"Expected status {sorted(allowed)}, got {response.status_code}. "
        f"Body: {mask_sensitive(response.text[:500])}"
    )


def assert_response_time(response: APIResponse, max_ms: int) -> None:
    assert (
        response.elapsed_ms <= max_ms
    ), f"Response took {response.elapsed_ms:.0f} ms, limit is {max_ms} ms"


def assert_header(response: APIResponse, name: str, contains: str) -> None:
    value = response.headers.get(name)
    assert value is not None, f"Header '{name}' missing. Present: {list(response.headers)}"
    assert contains.lower() in value.lower(), f"Header '{name}'='{value}' lacks '{contains}'"


def _schema_error_message(error: ValidationError) -> str:
    # jsonschema embeds the whole failing object in some messages; keep reports free of payloads.
    message = error.message
    if isinstance(error.instance, dict | list):
        message = message.replace(repr(error.instance), "<object>")
    return mask_sensitive(message)


def assert_json_schema(instance: Any, schema: Mapping[str, Any]) -> None:
    # Hide this frame so PyTest does not print the raw payload argument in tracebacks.
    __tracebackhide__ = True
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda e: [str(p) for p in e.path])
    violations = [
        f"  - {'/'.join(map(str, e.path)) or '<root>'}: {_schema_error_message(e)}" for e in errors
    ]
    assert not violations, "JSON schema violations:\n" + "\n".join(violations)


def assert_subset(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> None:
    """Every key/value in ``expected`` must be present and equal in ``actual``."""
    mismatches = {
        key: {"expected": value, "actual": actual.get(key, "<missing>")}
        for key, value in expected.items()
        if actual.get(key, object()) != value
    }
    assert not mismatches, f"Field mismatches: {mismatches}"


def assert_close(actual: float, expected: float, tolerance: float = 0.01) -> None:
    assert abs(actual - expected) <= tolerance, f"Expected {expected} ± {tolerance}, got {actual}"
