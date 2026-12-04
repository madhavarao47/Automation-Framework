"""Unit tests for log/evidence masking."""

from __future__ import annotations

import logging

import pytest

from qa_framework.core.logger import MASK, SensitiveDataFilter, mask_mapping, mask_sensitive


@pytest.mark.parametrize(
    "raw",
    [
        'password="hunter2"',
        "password: hunter2",
        '{"password": "hunter2"}',
        "token=hunter2",
        "Authorization: Bearer hunter2",
        "api_key=hunter2",
    ],
)
def test_mask_sensitive_hides_secret_values(raw: str) -> None:
    masked = mask_sensitive(raw)

    assert "hunter2" not in masked
    assert MASK in masked


def test_mask_sensitive_keeps_non_sensitive_text() -> None:
    assert mask_sensitive("username=standard_user status=200") == (
        "username=standard_user status=200"
    )


def test_mask_mapping_masks_nested_keys() -> None:
    payload = {
        "username": "emilys",
        "password": "hunter2",
        "nested": [{"accessToken": "abc", "id": 1}],
    }

    assert mask_mapping(payload) == {
        "username": "emilys",
        "password": MASK,
        "nested": [{"accessToken": MASK, "id": 1}],
    }


def test_filter_masks_formatted_log_records() -> None:
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "login with password=%s", ("hunter2",), None
    )

    SensitiveDataFilter().filter(record)

    assert record.getMessage() == f"login with password={MASK}"
