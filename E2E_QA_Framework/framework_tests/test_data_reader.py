"""Unit tests for utilities.data_reader."""

from __future__ import annotations

import json

import pytest

from qa_framework.core.exceptions import TestDataError
from qa_framework.core.settings import PROJECT_DIR_ENV
from qa_framework.utilities import data_reader


@pytest.fixture
def data_dir(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(PROJECT_DIR_ENV, str(tmp_path))
    data_reader._load_json.cache_clear()
    data_dir = tmp_path / "test_data"
    data_dir.mkdir()
    yield data_dir
    data_reader._load_json.cache_clear()


def _write(path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_read_json_returns_independent_copies(data_dir) -> None:
    _write(data_dir / "ui_data" / "a.json", {"items": [1]})

    first = data_reader.read_json("ui_data/a.json")
    first["items"].append(2)

    assert data_reader.read_json("ui_data/a.json") == {"items": [1]}


def test_environment_specific_file_is_preferred(data_dir) -> None:
    _write(data_dir / "ui_data" / "a.json", {"source": "default"})
    _write(data_dir / "ui_data" / "staging" / "a.json", {"source": "staging"})

    assert data_reader.read_json("ui_data/a.json", "staging") == {"source": "staging"}
    assert data_reader.read_json("ui_data/a.json", "qa") == {"source": "default"}


def test_read_dataset_and_case_ids(data_dir) -> None:
    _write(data_dir / "d.json", {"cases": [{"id": "one"}, {"name": "no-id"}]})

    cases = data_reader.read_dataset("d.json", "cases")

    assert data_reader.case_ids(cases) == ["one", "1"]


def test_missing_dataset_key_raises(data_dir) -> None:
    _write(data_dir / "d.json", {"cases": {}})

    with pytest.raises(TestDataError, match="Dataset 'cases'"):
        data_reader.read_dataset("d.json", "cases")


def test_missing_file_raises(data_dir) -> None:
    with pytest.raises(TestDataError, match="not found"):
        data_reader.read_json("nope.json")


def test_invalid_json_raises(data_dir) -> None:
    (data_dir / "bad.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(TestDataError, match="Invalid JSON"):
        data_reader.read_json("bad.json")


def test_path_traversal_is_rejected(data_dir) -> None:
    with pytest.raises(TestDataError, match="escapes"):
        data_reader.read_json("../outside.json")


def test_unique_reference_is_unique_and_prefixed() -> None:
    references = {data_reader.unique_reference("QA") for _ in range(200)}

    assert len(references) == 200
    assert all(ref.startswith("QA-") for ref in references)
