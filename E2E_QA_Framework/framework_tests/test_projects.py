"""Unit tests for the project registry and scaffolding."""

from __future__ import annotations

from pathlib import Path

import pytest

from qa_framework.core.config_manager import ConfigManager
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.projects import create_project, get_project, list_projects, validate_name


def test_create_project_scaffolds_a_loadable_project(tmp_path: Path) -> None:
    project = create_project("shop", "https://shop.test/", "https://api.shop.test", tmp_path)

    assert project.ui_base_url == "https://shop.test"
    assert project.api_base_url == "https://api.shop.test"
    assert project.environments == ["dev", "qa", "staging"]
    assert project.test_files("ui") == ["tests/ui/test_smoke.py"]
    assert project.recordings() == []
    assert "__PROJECT_NAME__" not in (project.path / "conftest.py").read_text()

    settings = ConfigManager("qa", project_dir=project.path).load()
    assert settings.ui.base_url == "https://shop.test"
    assert settings.database.name == "shop"


def test_projects_are_listed_and_retrieved(tmp_path: Path) -> None:
    create_project("alpha", "https://a.test", "https://a.test", tmp_path)
    create_project("beta", "https://b.test", "https://b.test", tmp_path)
    (tmp_path / "not_a_project").mkdir()

    assert [p.name for p in list_projects(tmp_path)] == ["alpha", "beta"]
    assert get_project("beta", tmp_path).ui_base_url == "https://b.test"


def test_existing_project_is_not_overwritten(tmp_path: Path) -> None:
    create_project("shop", "https://shop.test", "https://shop.test", tmp_path)

    with pytest.raises(ConfigurationError, match="already exists"):
        create_project("shop", "https://other.test", "https://other.test", tmp_path)


@pytest.mark.parametrize("name", ["", "A", "1abc", "../evil", "my-app", "x" * 41])
def test_invalid_project_names_are_rejected(name: str) -> None:
    with pytest.raises(ConfigurationError, match="Project name"):
        validate_name(name)


@pytest.mark.parametrize(
    "url", ["ftp://x.test", "not a url", 'https://x.test/"\ninjected: true', "javascript:alert(1)"]
)
def test_invalid_urls_are_rejected(url: str, tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        create_project("shop", url, "https://api.test", tmp_path)
    assert not (tmp_path / "shop").exists()


def test_unknown_project_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="does not exist"):
        get_project("missing", tmp_path)
