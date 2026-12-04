"""Unit tests for utilities.retry_handler."""

from __future__ import annotations

import pytest

from qa_framework.utilities import retry_handler
from qa_framework.utilities.retry_handler import retry


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(retry_handler.time, "sleep", waits.append)
    return waits


def test_returns_after_transient_failures(no_sleep: list[float]) -> None:
    calls = {"count": 0}

    @retry((ConnectionError,), attempts=3, delay_seconds=1, backoff=2)
    def flaky() -> str:
        calls["count"] += 1
        if calls["count"] < 3:
            raise ConnectionError("down")
        return "ok"

    assert flaky() == "ok"
    assert calls["count"] == 3
    assert no_sleep == [1, 2]


def test_reraises_after_last_attempt() -> None:
    @retry((ConnectionError,), attempts=2)
    def always_down() -> None:
        raise ConnectionError("down")

    with pytest.raises(ConnectionError, match="down"):
        always_down()


def test_unlisted_exceptions_are_not_retried() -> None:
    calls = {"count": 0}

    @retry((ConnectionError,), attempts=5)
    def broken() -> None:
        calls["count"] += 1
        raise ValueError("defect")

    with pytest.raises(ValueError, match="defect"):
        broken()
    assert calls["count"] == 1


def test_invalid_attempts_rejected() -> None:
    with pytest.raises(ValueError, match="attempts"):
        retry((Exception,), attempts=0)
