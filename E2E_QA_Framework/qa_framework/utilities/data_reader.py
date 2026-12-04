"""Test data loading (JSON, environment-specific overrides) and unique data generation."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from qa_framework.core.exceptions import TestDataError
from qa_framework.core.settings import project_root


def test_data_dir() -> Path:
    return project_root() / "test_data"


test_data_dir.__test__ = False  # not a PyTest test despite the name


@lru_cache(maxsize=64)
def _load_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise TestDataError(f"Test data file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise TestDataError(f"Invalid JSON in {path}: {exc}") from exc


def _resolve(relative_path: str, environment: str | None) -> Path:
    """Prefer ``<dir>/<env>/<file>`` over ``<dir>/<file>`` when an environment is given."""
    root = test_data_dir().resolve()
    base = (root / relative_path).resolve()
    if not base.is_relative_to(root):
        raise TestDataError(f"Test data path escapes test_data/: {relative_path}")
    if environment:
        env_specific = base.parent / environment / base.name
        if env_specific.is_file():
            return env_specific
    return base


def read_json(relative_path: str, environment: str | None = None) -> Any:
    """Load JSON from ``test_data/``. Returned objects are copies, safe to mutate."""
    return json.loads(json.dumps(_load_json(_resolve(relative_path, environment))))


def read_dataset(
    relative_path: str, key: str, environment: str | None = None
) -> list[dict[str, Any]]:
    """Load a named list of cases, e.g. ``read_dataset("ui_data/login.json", "invalid")``."""
    data = read_json(relative_path, environment)
    if key not in data or not isinstance(data[key], list):
        raise TestDataError(f"Dataset '{key}' (list) not found in {relative_path}")
    return data[key]


def case_ids(cases: list[dict[str, Any]], field: str = "id") -> list[str]:
    """Readable PyTest IDs for parametrised datasets."""
    return [str(case.get(field, index)) for index, case in enumerate(cases)]


def unique_suffix(length: int = 8) -> str:
    return uuid.uuid4().hex[:length]


def unique_reference(prefix: str = "QA") -> str:
    """Collision-free reference, safe across parallel xdist workers."""
    return f"{prefix}-{datetime.now(UTC):%Y%m%d%H%M%S}-{unique_suffix()}"
