"""Project registry: discover, inspect and scaffold projects under projects/."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import PROJECTS_DIR

PROJECT_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates" / "project"
LAYERS = ("ui", "api", "database", "integration", "e2e", "mobile")


@dataclass(frozen=True)
class Project:
    name: str
    path: Path
    config: dict[str, Any]

    @property
    def ui_base_url(self) -> str:
        return str(self.config.get("ui", {}).get("base_url", ""))

    @property
    def api_base_url(self) -> str:
        return str(self.config.get("api", {}).get("base_url", ""))

    @property
    def test_id_attribute(self) -> str:
        return str(self.config.get("ui", {}).get("test_id_attribute", "data-testid"))

    @property
    def environments(self) -> list[str]:
        return sorted(p.stem for p in (self.path / "config" / "environments").glob("*.yaml"))

    @property
    def recordings_dir(self) -> Path:
        return self.path / "recordings"

    @property
    def runs_dir(self) -> Path:
        return self.path / "reports" / "runs"

    def recordings(self) -> list[str]:
        return sorted(p.name for p in self.recordings_dir.glob("test_*.py"))

    def test_files(self, layer: str) -> list[str]:
        """Test modules of a layer as project-relative POSIX paths."""
        layer_dir = self.path / "tests" / layer
        return sorted(p.relative_to(self.path).as_posix() for p in layer_dir.rglob("test_*.py"))


def _is_project(path: Path) -> bool:
    return (path / "pytest.ini").is_file() and (path / "config" / "config.yaml").is_file()


def _read_config(path: Path) -> dict[str, Any]:
    # Raw YAML only: loading Settings would import the project's .env into this process.
    with (path / "config" / "config.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def validate_name(name: str) -> str:
    if not PROJECT_NAME_PATTERN.fullmatch(name):
        raise ConfigurationError(
            "Project name must be 2-40 chars: lowercase letters, digits, underscores, "
            "starting with a letter."
        )
    return name


def list_projects(projects_dir: Path | None = None) -> list[Project]:
    projects_dir = projects_dir or PROJECTS_DIR
    if not projects_dir.is_dir():
        return []
    return [
        Project(p.name, p, _read_config(p))
        for p in sorted(projects_dir.iterdir())
        if p.is_dir() and PROJECT_NAME_PATTERN.fullmatch(p.name) and _is_project(p)
    ]


def get_project(name: str, projects_dir: Path | None = None) -> Project:
    path = (projects_dir or PROJECTS_DIR) / validate_name(name)
    if not _is_project(path):
        raise ConfigurationError(f"Project '{name}' does not exist")
    return Project(name, path, _read_config(path))


def _validate_url(value: str, field: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigurationError(f"{field} must be an http(s) URL, got '{value}'")
    if any(ch in value for ch in "\"'\n\r\\ "):
        raise ConfigurationError(f"{field} contains invalid characters")
    return value.strip().rstrip("/")


def create_project(
    name: str, ui_base_url: str, api_base_url: str, projects_dir: Path | None = None
) -> Project:
    """Copy the project template, substituting the name and base URLs."""
    validate_name(name)
    projects_dir = projects_dir or PROJECTS_DIR
    replacements = {
        "__PROJECT_NAME__": name,
        # JSON strings are valid double-quoted YAML scalars.
        "__UI_BASE_URL__": json.dumps(_validate_url(ui_base_url, "UI base URL")),
        "__API_BASE_URL__": json.dumps(_validate_url(api_base_url, "API base URL")),
    }
    target = projects_dir / name
    if target.exists():
        raise ConfigurationError(f"Project '{name}' already exists")

    shutil.copytree(TEMPLATE_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
    for path in target.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".ini", ".yaml", ".example", ".md"}:
            content = path.read_text(encoding="utf-8")
            for placeholder, value in replacements.items():
                content = content.replace(placeholder, value)
            path.write_text(content, encoding="utf-8")
    return get_project(name, projects_dir)
