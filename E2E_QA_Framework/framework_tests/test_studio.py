"""UI Studio API tests (Flask test client; recorder/player subprocesses are not started)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from portal import app as portal_app
from portal.runner import RunManager
from portal.studio import RecordingStore
from qa_framework import projects
from qa_framework.projects import Project, create_project
from qa_framework.ui.codegen import GeneratedFile
from qa_framework.ui.recording import Recording, actions_from_events

SAME_ORIGIN = {"Origin": "http://localhost"}
URL = "https://shop.test/"


def _recording(name: str = "checkout") -> Recording:
    events = [
        {"action": "fill", "value": "standard_user", "url": URL,
         "target": {"name": "Username", "fingerprint": {"tag": "input"},
                    "candidates": [{"strategy": "testid", "value": "username"}]}},
        {"action": "click", "url": URL,
         "target": {"name": "Login", "fingerprint": {"tag": "button"},
                    "candidates": [{"strategy": "role", "value": "button", "name": "Login"}]}},
    ]  # fmt: skip
    return Recording(name, URL, actions=actions_from_events(events, URL))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path)
    created = create_project("shop", "https://shop.test", "https://api.shop.test", tmp_path)
    (created.path / ".env").write_text("UI_PASSWORD=do-not-leak\n")
    RecordingStore(created).save(_recording())
    return created


@pytest.fixture
def client(project: Project) -> FlaskClient:
    return portal_app.create_app(RunManager()).test_client()


def post(client: FlaskClient, path: str, body: dict | None = None):
    return client.post(path, data=json.dumps(body or {}), content_type="application/json",
                       headers=SAME_ORIGIN)  # fmt: skip


LABELS = (
    "Configuration", "Start Recording", "Stop Recording", "Playback", "Generate Code",
    "Convert to POM", "Download", "Copy Code", "Clear", "Export", "Import", "Test Code",
    "Page Objects", "Config Files", "Network", "Screenshots", "Debugger",
)  # fmt: skip


def test_studio_page_renders_reference_layout(client: FlaskClient) -> None:
    html = client.get("/p/shop/ui/studio").get_data(as_text=True)

    for label in LABELS:
        assert label in html, label


def test_state_lists_recordings_and_only_supported_outputs(client: FlaskClient) -> None:
    data = client.get("/api/p/shop/ui/state").get_json()

    assert [r["name"] for r in data["recordings"]] == ["checkout"]
    enabled = {(lang["value"]) for lang in data["config"]["languages"] if lang["enabled"]}
    assert enabled == {"python"}
    assert data["config"]["supported"] == [["python", "pytest"]]


def test_get_recording_returns_valid_previews(client: FlaskClient) -> None:
    data = client.get("/api/p/shop/ui/recordings/checkout").get_json()

    assert data["recording"]["actions"][1]["locator"] == 'page.get_by_test_id("username")'
    assert data["code"]["test"]["error"] is None
    assert any(f["path"].endswith("home_page.py") for f in data["code"]["pom"])


def test_save_edits_reorders_and_validates(client: FlaskClient, project: Project) -> None:
    actions = client.get("/api/p/shop/ui/recordings/checkout").get_json()["recording"]["actions"]
    actions.reverse()
    actions[0]["enabled"] = False

    saved = post(client, "/api/p/shop/ui/recordings/checkout/save", {"actions": actions})
    bad = post(client, "/api/p/shop/ui/recordings/checkout/save", {"actions": [{"type": "rm -rf"}]})

    assert saved.status_code == 200
    assert saved.get_json()["recording"]["actions"][0]["type"] == "click"
    assert bad.status_code == 400
    assert "Unknown action" in bad.get_json()["error"]


def test_generate_and_pom_write_only_generated_folders(
    client: FlaskClient, project: Project
) -> None:
    written = post(client, "/api/p/shop/ui/recordings/checkout/generate", {"pom": True}).get_json()

    assert "recordings/test_checkout.py" in written["written"]
    assert "tests/ui/recorded/test_checkout.py" in written["written"]
    assert (project.path / "pages/generated/__init__.py").is_file()
    assert (project.path / "tests/ui/recorded/__init__.py").is_file()
    assert (project.path / "test_data/recorded/checkout.json").is_file()


@pytest.mark.parametrize(
    "path", ["conftest.py", "../evil.py", "recordings/../conftest.py", "/abs/x.py", "pages/x.py"]
)
def test_store_refuses_to_write_outside_generated_folders(project: Project, path: str) -> None:
    with pytest.raises(Exception, match="Refusing"):
        RecordingStore(project).write_files([GeneratedFile(path, "x = 1\n")])


def test_export_import_round_trip_and_conflicts(client: FlaskClient) -> None:
    exported = client.get("/api/p/shop/ui/recordings/checkout/export")
    payload = json.loads(exported.get_data(as_text=True))

    conflict = post(client, "/api/p/shop/ui/recordings/import", {"recording": payload})
    renamed = post(client, "/api/p/shop/ui/recordings/import",
                   {"recording": payload, "name": "checkout_copy"})  # fmt: skip
    garbage = post(client, "/api/p/shop/ui/recordings/import", {"recording": "nope"})

    assert "attachment" in exported.headers["Content-Disposition"]
    assert conflict.status_code == 400
    assert renamed.status_code == 200
    assert renamed.get_json()["recording"]["source"] == "imported"
    assert garbage.status_code == 400


def test_download_zip_contains_runnable_project_files(client: FlaskClient) -> None:
    response = client.get("/api/p/shop/ui/recordings/checkout/download")
    names = set(zipfile.ZipFile(io.BytesIO(response.data)).namelist())

    assert {"recordings/checkout.json", "recordings/test_checkout.py", "pytest.ini",
            "conftest.py", "tests/ui/recorded/test_checkout.py",
            "pages/generated/checkout/home_page.py"} <= names  # fmt: skip
    assert ".env" not in names


def test_config_files_never_include_secrets(client: FlaskClient) -> None:
    files = client.get("/api/p/shop/ui/config-files").get_json()["files"]

    assert "pytest.ini" in {f["path"] for f in files}
    assert ".env" not in {f["path"] for f in files}
    assert "do-not-leak" not in json.dumps(files)


def test_record_start_validates_input(client: FlaskClient) -> None:
    for body in (
        {"name": "../x", "url": URL},
        {"name": "ok", "url": "file:///etc/passwd"},
        {"name": "ok", "url": URL, "browser": "ie"},
        {"name": "checkout", "url": URL},  # exists, no overwrite
    ):
        assert post(client, "/api/p/shop/ui/record/start", body).status_code == 400, body


def test_playback_requires_saved_recording_and_valid_options(client: FlaskClient) -> None:
    assert post(client, "/api/p/shop/ui/recordings/missing/play").status_code == 400
    bad_speed = post(client, "/api/p/shop/ui/recordings/checkout/play", {"speed": "warp"})
    assert bad_speed.status_code == 400


def test_studio_posts_require_same_origin(client: FlaskClient) -> None:
    response = client.post(
        "/api/p/shop/ui/recordings/checkout/delete", headers={"Origin": "http://evil.test"}
    )
    assert response.status_code == 403
