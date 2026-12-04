"""UI Studio services: structured recordings, generated files and artifacts for one project."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import FRAMEWORK_ROOT
from qa_framework.projects import Project
from qa_framework.ui.codegen import (
    CodeOptions,
    GeneratedFile,
    convert_to_pom,
    generate_test,
    validate_python,
)
from qa_framework.ui.recording import (
    STRATEGIES,
    Candidate,
    Recording,
    actions_from_events,
    load_recording,
    save_recording,
    validate_recording_name,
)

# Generated code may only be written below these project folders.
WRITABLE_ROOTS = ("recordings", "pages/generated", "tests/ui/recorded", "test_data/recorded")
CONFIG_FILES = (
    "pytest.ini",
    "conftest.py",
    "config/config.yaml",
    "config/environments/dev.yaml",
    "config/environments/qa.yaml",
    "config/environments/staging.yaml",
    ".env.example",
)
MAX_JSONL_LINES = 5000


def read_jsonl(path: Path, limit: int = MAX_JSONL_LINES) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # partially written last line while the process is running
            if len(records) >= limit:
                break
    return records


class RecordingStore:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.root = project.path

    # ------------------------------------------------------------------ recordings
    def path(self, name: str) -> Path:
        return self.project.recordings_dir / f"{validate_recording_name(name)}.json"

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.project.recordings_dir.glob("*.json"))

    def summaries(self) -> list[dict[str, Any]]:
        out = []
        for name in self.names():
            try:
                rec = load_recording(self.path(name))
            except ConfigurationError:
                continue
            out.append(
                {
                    "name": name,
                    "actions": len(rec.actions),
                    "assertions": sum(a.type.startswith("assert_") for a in rec.actions),
                    "updated_at": rec.updated_at,
                    "browser": rec.browser,
                    "has_test": (self.project.recordings_dir / f"test_{name}.py").is_file(),
                    "has_pom": (self.root / f"tests/ui/recorded/test_{name}.py").is_file(),
                }
            )
        return out

    def legacy_scripts(self) -> list[str]:
        """Native-codegen scripts (no structured JSON)."""
        structured = {f"test_{n}.py" for n in self.names()}
        return [f for f in self.project.recordings() if f not in structured]

    def load(self, name: str) -> Recording:
        path = self.path(name)
        if not path.is_file():
            raise ConfigurationError(f"Recording '{name}' not found")
        return load_recording(path)

    def save(self, recording: Recording) -> None:
        save_recording(self.path(recording.name), recording)

    def update(self, name: str, data: dict[str, Any]) -> Recording:
        current = self.load(name)
        merged = {**current.to_dict(), **data, "name": name, "created_at": current.created_at}
        recording = Recording.from_dict(merged)
        self.save(recording)
        return recording

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)

    def accept_heal(self, name: str, step: int, heal: dict[str, Any]) -> Recording:
        """Promote the locator a heal used to primary for that step."""
        recording = self.load(name)
        if not 1 <= step <= len(recording.actions):
            raise ConfigurationError(f"Step {step} does not exist")
        action = recording.actions[step - 1]
        if action.target is None:
            raise ConfigurationError(f"Step {step} has no element target")
        original = heal.get("original", {})
        if (original.get("strategy"), original.get("value")) != (
            action.target.primary.strategy, action.target.primary.value
        ):  # fmt: skip
            raise ConfigurationError("The recording changed since this heal; play it again")
        if heal.get("strategy") == "fallback":
            used = heal.get("healed_with", {})
            new = [Candidate(used["strategy"], used["value"], used.get("name"), used.get("nth"))]
        else:
            new = [
                Candidate(c["strategy"], c["value"], c.get("name"), c.get("nth"))
                for c in heal.get("new_candidates", [])
                if c.get("strategy") in STRATEGIES and "data-qa-heal" not in str(c.get("value"))
            ]
            if not new:
                raise ConfigurationError("The heal did not produce a reusable locator")
            if heal.get("fingerprint"):
                action.target.fingerprint = heal["fingerprint"]
        rest = [c for c in action.target.candidates if c not in new]
        action.target.candidates = [*new, *rest]
        action.note = f"locator healed ({heal.get('strategy')}) and accepted"
        self.save(recording)
        return recording

    def import_recording(self, data: dict[str, Any], name: str | None = None) -> Recording:
        if name:
            data = {**data, "name": name}
        recording = Recording.from_dict({**data, "source": "imported"})
        if self.path(recording.name).exists():
            raise ConfigurationError(f"Recording '{recording.name}' already exists")
        if (self.project.recordings_dir / f"test_{recording.name}.py").exists():
            raise ConfigurationError(f"A script named test_{recording.name}.py already exists")
        self.save(recording)
        return recording

    def export(self, name: str) -> str:
        return json.dumps(self.load(name).to_dict(), indent=2)

    # ------------------------------------------------------------------ live sessions
    @staticmethod
    def session_events(session: Path) -> list[dict[str, Any]]:
        return read_jsonl(session / "events.jsonl")

    def build_from_session(self, session: Path, name: str, url: str, browser: str) -> Recording:
        actions = actions_from_events(self.session_events(session), url)
        return Recording(name=name, start_url=url, browser=browser, actions=actions)

    def finalize_session(self, session: Path, name: str, url: str, browser: str) -> Recording:
        recording = self.build_from_session(session, name, url, browser)
        self.save(recording)
        return recording

    # ------------------------------------------------------------------ code
    def preview(self, recording: Recording, options: CodeOptions) -> dict[str, Any]:
        test = generate_test(recording, options)
        pom = convert_to_pom(recording, options)
        return {
            "test": {"path": f"recordings/test_{recording.name}.py", "content": test,
                     "error": validate_python(test)},
            "pom": [
                {"path": f.path, "content": f.content,
                 "error": validate_python(f.content) if f.path.endswith(".py") else None}
                for f in pom.files
            ],
        }  # fmt: skip

    def _safe_target(self, relative: str) -> Path:
        posix = PurePosixPath(relative)
        if (
            posix.is_absolute()
            or ".." in posix.parts
            or not any(str(posix).startswith(f"{root}/") for root in WRITABLE_ROOTS)
        ):
            raise ConfigurationError(f"Refusing to write outside generated folders: {relative}")
        return self.root / Path(*posix.parts)

    def write_files(self, files: list[GeneratedFile]) -> list[str]:
        written = []
        for file in files:
            if file.path.endswith(".py") and (error := validate_python(file.content)):
                raise ConfigurationError(f"Generated {file.path} is invalid ({error})")
            target = self._safe_target(file.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(file.content, encoding="utf-8")
            written.append(file.path)
        for package in ("pages/generated", "tests/ui/recorded"):
            init = self.root / package / "__init__.py"
            if (self.root / package).is_dir() and not init.exists():
                init.write_text("", encoding="utf-8")
        return written

    def generate(self, name: str, options: CodeOptions) -> list[str]:
        recording = self.load(name)
        test = GeneratedFile(f"recordings/test_{name}.py", generate_test(recording, options))
        return self.write_files([test])

    def convert_to_pom(self, name: str, options: CodeOptions) -> list[str]:
        return self.write_files(convert_to_pom(self.load(name), options).files)

    def download_zip(self, name: str, options: CodeOptions) -> bytes:
        """Recording + generated test + POM project files, runnable with the shared engine."""
        recording = self.load(name)
        pom = convert_to_pom(recording, options)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(f"recordings/{name}.json", self.export(name))
            archive.writestr(f"recordings/test_{name}.py", generate_test(recording, options))
            for file in pom.files:
                archive.writestr(file.path, file.content)
            archive.writestr("pages/__init__.py", "")
            archive.writestr("pages/generated/__init__.py", "")
            archive.writestr("tests/__init__.py", "")
            archive.writestr("tests/ui/__init__.py", "")
            archive.writestr("tests/ui/recorded/__init__.py", "")
            for relative in ("pytest.ini", "conftest.py", "config/config.yaml", ".env.example",
                             "config/environments/qa.yaml"):  # fmt: skip
                source = self.root / relative
                if source.is_file():
                    archive.write(source, relative)
        return buffer.getvalue()

    # ------------------------------------------------------------------ config files
    def config_files(self) -> list[dict[str, str]]:
        files = [
            {"path": rel, "content": (self.root / rel).read_text(encoding="utf-8")}
            for rel in CONFIG_FILES
            if (self.root / rel).is_file()
        ]
        requirements = FRAMEWORK_ROOT / "requirements.txt"
        if requirements.is_file():
            files.append({"path": "requirements.txt (framework)",
                          "content": requirements.read_text(encoding="utf-8")})  # fmt: skip
        return files
