"""Visual regression tests: pixel comparison, masking, playback visual checks and the portal API."""

from __future__ import annotations

import functools
import json
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from flask.testing import FlaskClient
from playwright.sync_api import Browser, Page, sync_playwright

from portal import app as portal_app
from portal.runner import RunManager
from qa_framework import projects
from qa_framework.core.config_manager import get_settings
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import PROJECT_DIR_ENV
from qa_framework.projects import create_project
from qa_framework.ui.codegen import CodeOptions, convert_to_pom, generate_test, validate_python
from qa_framework.ui.player import play
from qa_framework.ui.recording import Action, Recording, save_recording
from qa_framework.ui.visual import compare_on_page, expect_visual, stable_screenshot

BOX = """<html><body style="margin:0;background:#fff">
<div style="width:200px;height:100px;background:{color}"></div>
<p id="clock" style="font:20px monospace">{clock}</p></body></html>"""


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    page = browser.new_page(viewport={"width": 400, "height": 300})
    yield page
    page.close()


def shot(page: Page, path: Path, color: str = "#2f6fed", clock: str = "10:00", **kw) -> Path:
    page.set_content(BOX.format(color=color, clock=clock))
    stable_screenshot(page, path, full_page=False, **kw)
    return path


def test_identical_images_match(page: Page, tmp_path: Path) -> None:
    a, b = shot(page, tmp_path / "a.png"), shot(page, tmp_path / "b.png")

    result = compare_on_page(page, a, b, tmp_path / "d.png")

    assert result.passed
    assert result.changed_pixels == 0
    assert result.changed_region is None
    assert (tmp_path / "d.png").stat().st_size > 0


def test_changed_region_is_measured_and_localised(page: Page, tmp_path: Path) -> None:
    a = shot(page, tmp_path / "a.png", color="#2f6fed")
    b = shot(page, tmp_path / "b.png", color="#e0525e")

    result = compare_on_page(page, a, b, tmp_path / "d.png")

    assert not result.passed
    assert result.diff_percent == pytest.approx(200 * 100 * 100 / (400 * 300), abs=0.5)
    assert result.changed_region == [0, 0, 200, 100]
    assert "exceeds" in result.message()


def test_tolerances_control_the_verdict(page: Page, tmp_path: Path) -> None:
    a = shot(page, tmp_path / "a.png", color="#2f6fed")
    b = shot(page, tmp_path / "b.png", color="#3070ee")  # imperceptible change

    assert compare_on_page(page, a, b, tmp_path / "d1.png", pixel_threshold=0.1).passed
    strict = compare_on_page(page, a, b, tmp_path / "d2.png", pixel_threshold=0.0)
    assert not strict.passed
    lenient = compare_on_page(page, a, b, tmp_path / "d3.png", pixel_threshold=0.0,
                              max_diff_percent=50)  # fmt: skip
    assert lenient.passed


def test_masking_ignores_dynamic_content(page: Page, tmp_path: Path) -> None:
    a = shot(page, tmp_path / "a.png", clock="10:00", mask=["#clock"])
    b = shot(page, tmp_path / "b.png", clock="10:01", mask=["#clock"])
    c = shot(page, tmp_path / "c.png", clock="10:01")
    d = shot(page, tmp_path / "d.png", clock="10:00")

    assert compare_on_page(page, a, b, tmp_path / "x.png").passed
    assert not compare_on_page(page, d, c, tmp_path / "y.png", max_diff_percent=0).passed


def test_viewport_change_is_reported_as_size_mismatch(
    browser: Browser, page: Page, tmp_path: Path
) -> None:
    a = shot(page, tmp_path / "a.png")
    other = browser.new_page(viewport={"width": 420, "height": 300})
    b = shot(other, tmp_path / "b.png")
    other.close()

    result = compare_on_page(page, a, b, tmp_path / "d.png")

    assert result.size_mismatch
    assert not result.passed
    assert "Size changed" in result.message()


def test_visual_action_validation() -> None:
    action = Action("assert_visual", value="Login_Page", options={"mask": ".a, .b"})
    assert action.value == "login_page"
    assert action.options["mask"] == [".a", ".b"]
    for bad in ({"max_diff_percent": 500}, {"evil": 1}, {"mask": ["x"] * 21}):
        with pytest.raises(ConfigurationError):
            Action("assert_visual", value="x", options=bad)
    with pytest.raises(ConfigurationError):
        Action("assert_visual", value="../etc")
    with pytest.raises(ConfigurationError, match="does not take options"):
        Action("goto", url="https://x.test", value="https://x.test", options={"mask": []})


def test_generated_code_uses_expect_visual() -> None:
    recording = Recording("vis", "https://x.test/", actions=[
        Action("goto", url="https://x.test/", value="https://x.test/"),
        Action("assert_visual", value="home", options={"mask": ["#clock"], "max_diff_percent": 1}),
    ])  # fmt: skip

    code = generate_test(recording, CodeOptions(pretty=False))
    pom = convert_to_pom(recording, CodeOptions(pretty=False))

    assert 'expect_visual(page, "home", mask=["#clock"], max_diff_percent=1.0)' in code
    assert "from qa_framework.ui.visual import expect_visual" in code
    assert validate_python(code) is None
    assert all(validate_python(f.content) is None for f in pom.files if f.path.endswith(".py"))


# --------------------------------------------------------------------------- playback + API
class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def site(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(BOX.format(color="#2f6fed", clock="10:00"), "utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/index.html", root
    server.shutdown()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: tuple[str, Path]):
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path / "projects")
    created = create_project("vis", site[0].rsplit("/", 1)[0], site[0], tmp_path / "projects")
    monkeypatch.setenv(PROJECT_DIR_ENV, str(created.path))
    get_settings.cache_clear()
    yield created
    get_settings.cache_clear()


def test_playback_visual_check_creates_baseline_then_detects_change(
    project, site: tuple[str, Path], tmp_path: Path
) -> None:
    url, root = site
    recording = Recording("vis", url, actions=[
        Action("goto", url=url, value=url),
        Action("assert_visual", value="home", options={"mask": ["#clock"]}),
    ])  # fmt: skip
    save_recording(project.recordings_dir / "vis.json", recording)

    def run(out: str) -> tuple[bool, list[dict]]:
        # The player normally runs in its own process; a thread keeps it apart from the
        # module's sync Playwright instance.
        outcome: list[bool] = []
        worker = threading.Thread(target=lambda: outcome.append(
            play(project.recordings_dir / "vis.json", tmp_path / out, "chromium", True,
                 "instant", False, "qa")))  # fmt: skip
        worker.start()
        worker.join(timeout=120)
        lines = (tmp_path / out / "events.jsonl").read_text().splitlines()
        return bool(outcome and outcome[0]), [json.loads(x) for x in lines]

    first_ok, first = run("r1")
    (root / "index.html").write_text(BOX.format(color="#2f6fed", clock="11:59"), "utf-8")
    second_ok, second = run("r2")  # only the masked clock changed
    (root / "index.html").write_text(BOX.format(color="#e0525e", clock="10:00"), "utf-8")
    third_ok, third = run("r3")

    visual = lambda events: next(e["visual"] for e in events if e["event"] == "visual")  # noqa: E731
    assert first_ok, first[-1]
    assert visual(first)["created"] is True
    assert list((project.path / "visual_baselines").glob("home--chromium-*.png"))
    assert second_ok
    assert visual(second)["passed"] is True
    assert not third_ok
    failure = next(e for e in third if e["event"] == "summary")["failure"]
    assert failure["category"] == "visual"
    assert "% of pixels changed" in failure["message"]
    assert (tmp_path / "r3" / "visual" / "002-diff.png").is_file()


def test_expect_visual_helper(project, site: tuple[str, Path], browser: Browser) -> None:
    url, root = site
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(url)
    assert expect_visual(page, "helper", mask=["#clock"]) is None  # baseline created
    assert expect_visual(page, "helper", mask=["#clock"]).passed
    (root / "index.html").write_text(BOX.format(color="#e0525e", clock="10:00"), "utf-8")
    page.goto(url)
    with pytest.raises(AssertionError, match="Visual check 'helper' failed"):
        expect_visual(page, "helper", mask=["#clock"])
    page.close()


@pytest.fixture
def client(project) -> FlaskClient:
    return portal_app.create_app(RunManager()).test_client()


def post(client: FlaskClient, path: str, body: dict | None = None):
    return client.post(path, data=json.dumps(body or {}), content_type="application/json",
                       headers={"Origin": "http://localhost"})  # fmt: skip


def test_portal_capture_baseline_compare_and_clear(
    client: FlaskClient, project, site: tuple[str, Path]
) -> None:
    url, root = site
    api = "/api/p/vis/ui/visual"
    first = post(client, f"{api}/capture", {"url": url, "name": "home", "mask": "#clock"})
    assert first.status_code == 200, first.get_json()
    capture = first.get_json()["capture"]
    baseline = post(
        client, f"{api}/baseline", {"source": f"capture:{capture['id']}", "name": "home"}
    ).get_json()["baseline"]
    assert baseline["id"] == "home--chromium-1440x900"

    (root / "index.html").write_text(BOX.format(color="#e0525e", clock="10:00"), "utf-8")
    second = post(client, f"{api}/capture", {"url": url, "name": "home", "mask": "#clock"})
    result = post(client, f"{api}/compare", {
        "source": f"capture:{second.get_json()['capture']['id']}", "baseline": baseline["id"],
    }).get_json()["result"]  # fmt: skip

    assert result["passed"] is False
    assert result["diff_percent"] > 0
    assert client.get(f"{api}/diff/{result['id']}.png").status_code == 200
    assert client.get(f"{api}/baseline/{baseline['id']}.png").status_code == 200
    listing = client.get(api).get_json()
    assert len(listing["captures"]) == 2
    assert post(client, f"{api}/clear").get_json()["removed"] == 3
    listing = client.get(api).get_json()
    assert listing["captures"] == []
    assert [b["id"] for b in listing["baselines"]] == ["home--chromium-1440x900"]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/capture", {"url": "file:///c:/windows/win.ini"}),
        ("/capture", {"url": "https://x.test", "browser": "ie"}),
        ("/baseline", {"source": "capture:../../secret"}),
        ("/baseline", {"source": "run:../x:1"}),
        ("/compare", {"source": "capture:20260101-000000-abcdef", "baseline": "../.env"}),
    ],
)
def test_portal_visual_rejects_bad_input(client: FlaskClient, path: str, body: dict) -> None:
    assert post(client, f"/api/p/vis/ui/visual{path}", body).status_code == 400


def test_portal_visual_files_are_validated(client: FlaskClient) -> None:
    for url in ("/api/p/vis/ui/visual/capture/..%2F..%2Fx.png", "/api/p/vis/ui/visual/other/x.png"):
        assert client.get(url).status_code == 404
