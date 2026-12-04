"""Portal tests with the Flask test client. Subprocesses are replaced by a fake runner."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask.testing import FlaskClient

from portal import app as portal_app
from portal.runner import RunManager, RunMeta
from qa_framework import projects
from qa_framework.projects import Project, create_project

SAME_ORIGIN = {"Origin": "http://localhost"}


class FakeRunManager(RunManager):
    def __init__(self) -> None:
        super().__init__()
        self.started: list[tuple[str, list[str]]] = []

    def _start(self, project: Project, kind: str, title: str, command: list[str], **kwargs):
        self.started.append((kind, command))
        return RunMeta(
            run_id="20260101-000000-abcdef", project=project.name, kind=kind,
            title=title, command=command, started_at="2026-01-01T00:00:00",
        )  # fmt: skip


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path)
    created = create_project("shop", "https://shop.test", "https://api.shop.test", tmp_path)
    (created.recordings_dir / "test_checkout.py").write_text("def test_x(page): ...\n")
    return created


@pytest.fixture
def runner() -> FakeRunManager:
    return FakeRunManager()


@pytest.fixture
def client(project: Project, runner: FakeRunManager) -> FlaskClient:
    return portal_app.create_app(runner).test_client()


def test_home_shows_four_modules(client: FlaskClient) -> None:
    html = client.get("/").get_data(as_text=True)

    for title in ("UI", "API", "Database", "Mobile"):
        assert f'<span class="tile-title">{title}</span>' in html


@pytest.mark.parametrize("module", ["ui", "api", "database", "mobile"])
def test_module_pages_render(client: FlaskClient, module: str) -> None:
    assert client.get(f"/p/shop/{module}").status_code == 200
    for page in portal_app.MODULE_PAGES[module]:
        html = client.get(f"/p/shop/{module}/{page.key}").get_data(as_text=True)
        assert page.purpose in html, page.key  # every page explains itself


@pytest.mark.parametrize("module", ["ui", "api", "database"])
def test_module_is_a_self_contained_section(client: FlaskClient, module: str) -> None:
    html = client.get(f"/p/shop/{module}").get_data(as_text=True)

    assert "&#8962; Home" in html
    for page in portal_app.MODULE_PAGES[module]:
        assert page.label.replace("&", "&amp;") in html
    stages = [s for s in portal_app.STAGES if f'<span class="stage">{s}</span>' in html]
    assert stages == [s for s in portal_app.STAGES  # workflow order is preserved
                      if any(p.stage == s for p in portal_app.MODULE_PAGES[module])]  # fmt: skip
    assert "Getting started" in html
    others = {"ui", "api", "database", "mobile"} - {module}
    for other in others:  # no cross-module tabs inside a section
        assert f'href="/p/shop/{other}"' not in html


def test_dashboards_show_statistics(client: FlaskClient) -> None:
    ui = client.get("/p/shop/ui").get_data(as_text=True)
    for label in ("Recordings", "Pass rate", "Quality gauges", "Runs, last 14 days",
                  "Recorded action types", "Primary locator strategies"):  # fmt: skip
        assert label in ui
    api = client.get("/p/shop/api").get_data(as_text=True)
    for label in ("Collections", "Endpoints", "p95 response", "HTTP methods", "Slowest endpoints"):
        assert label in api
    home = client.get("/").get_data(as_text=True)
    assert "Overall pass rate" in home
    assert "All modules, last 14 days" in home
    order = ["1. Choose a module", "2. How every module is organised", "3. Project health"]
    assert [home.index(heading) for heading in order] == sorted(home.index(h) for h in order)


def test_pages_link_to_the_next_workflow_step(client: FlaskClient) -> None:
    html = client.get("/p/shop/ui/studio").get_data(as_text=True)
    assert 'href="/p/shop/ui/suites">Next: Run Suites' in html


def test_unknown_section_page_404(client: FlaskClient) -> None:
    assert client.get("/p/shop/ui/schemas").status_code == 404
    assert client.get("/p/shop/mobile/runs").status_code == 404


def test_ui_page_lists_recordings(client: FlaskClient) -> None:
    html = client.get("/p/shop/ui/suites").get_data(as_text=True)

    assert 'value="recordings/test_checkout.py"' in html


def test_unknown_project_and_module_404(client: FlaskClient) -> None:
    assert client.get("/p/nope/ui").status_code == 404
    assert client.get("/p/shop/desktop").status_code == 404


def test_record_starts_codegen_with_validated_arguments(
    client: FlaskClient, runner: FakeRunManager, project: Project
) -> None:
    response = client.post(
        "/p/shop/ui/record",
        data={
            "recording_name": "login_flow",
            "url": "https://shop.test/login",
            "browser": "firefox",
        },
        headers=SAME_ORIGIN,
    )

    assert response.status_code == 302
    kind, command = runner.started[0]
    assert kind == "record"
    assert command[1:5] == ["-m", "playwright", "codegen", "--target"]
    assert str(project.recordings_dir / "test_login_flow.py") in command
    assert command[-1] == "https://shop.test/login"


@pytest.mark.parametrize(
    "form",
    [
        {"recording_name": "../evil", "browser": "chromium"},
        {"recording_name": "ok", "browser": "ie"},
        {"recording_name": "ok", "browser": "chromium", "url": "file:///etc/passwd"},
        {"recording_name": "checkout", "browser": "chromium"},  # already exists
    ],
)
def test_invalid_recording_requests_are_rejected(
    client: FlaskClient, runner: FakeRunManager, form: dict[str, str]
) -> None:
    response = client.post("/p/shop/ui/record", data=form, headers=SAME_ORIGIN)

    assert response.status_code == 400
    assert runner.started == []


def test_play_recording_headed(client: FlaskClient, runner: FakeRunManager) -> None:
    response = client.post(
        "/p/shop/ui/run",
        data={
            "target": "recordings/test_checkout.py",
            "environment": "qa",
            "browser": "webkit",
            "headed": "on",
            "slow_mo_ms": "500",
        },
        headers=SAME_ORIGIN,
    )

    assert response.status_code == 302
    kind, command = runner.started[0]
    assert kind == "ui"
    assert "recordings/test_checkout.py" in command
    assert {"--headed", "webkit"} <= set(command)


@pytest.mark.parametrize(
    "target", ["--collect-only", "tests/../../outside", "conftest.py", "-p evil", ""]
)
def test_only_listed_targets_can_run(
    client: FlaskClient, runner: FakeRunManager, target: str
) -> None:
    response = client.post(
        "/p/shop/api/run", data={"target": target, "environment": "qa"}, headers=SAME_ORIGIN
    )

    assert response.status_code == 400
    assert runner.started == []


def test_api_suite_runs_without_browser_options(
    client: FlaskClient, runner: FakeRunManager
) -> None:
    client.post(
        "/p/shop/api/run",
        data={"target": "tests/api", "environment": "staging", "headed": "on"},
        headers=SAME_ORIGIN,
    )

    _, command = runner.started[0]
    assert "tests/api" in command
    assert "--headed" not in command
    assert command[command.index("--env") + 1] == "staging"


def test_cross_origin_posts_are_blocked(client: FlaskClient, runner: FakeRunManager) -> None:
    response = client.post(
        "/p/shop/api/run",
        data={"target": "tests/api"},
        headers={"Origin": "http://evil.example"},
    )

    assert response.status_code == 403
    assert client.post("/p/shop/api/run", data={"target": "tests/api"}).status_code == 403
    assert runner.started == []


def test_create_project_through_portal(client: FlaskClient, tmp_path: Path) -> None:
    response = client.post(
        "/projects/new",
        data={"name": "crm", "ui_base_url": "https://crm.test", "api_base_url": "https://crm.test"},
        headers=SAME_ORIGIN,
    )

    assert response.status_code == 302
    assert (tmp_path / "crm" / "pytest.ini").is_file()


def test_delete_recording(client: FlaskClient, project: Project) -> None:
    response = client.post("/p/shop/recordings/test_checkout.py/delete", headers=SAME_ORIGIN)

    assert response.status_code == 302
    assert project.recordings() == []


def test_invalid_run_id_is_404(client: FlaskClient) -> None:
    assert client.get("/p/shop/runs/..%2F..%2Fsecrets").status_code == 404
    assert client.get("/p/shop/runs/20260101-000000-ffffff").status_code == 404
