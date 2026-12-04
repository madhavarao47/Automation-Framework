"""Real-browser tests: recorder capture -> recording -> playback, against a local page."""

from __future__ import annotations

import functools
import json
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from qa_framework.core.config_manager import get_settings
from qa_framework.core.settings import PROJECT_DIR_ENV
from qa_framework.projects import create_project
from qa_framework.ui.player import play
from qa_framework.ui.recorder import Recorder
from qa_framework.ui.recording import Recording, actions_from_events, save_recording

PAGE = """<!doctype html><html><head><title>Shop</title></head><body>
<form id="f">
  <input id="user-name" data-testid="username" placeholder="Username">
  <input id="password" data-testid="password" type="password" placeholder="Password">
  <select data-testid="sort"><option value="az">A-Z</option><option value="za">Z-A</option></select>
  <label><input type="checkbox" id="remember"> Remember me</label>
  <button data-testid="login-button" type="submit">Login</button>
</form>
<h1 id="msg"></h1>
<script>
  document.getElementById("f").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = document.getElementById("user-name").value;
    document.getElementById("msg").textContent = "Welcome " + name;
  });
</script></body></html>"""

# Two rows with identical buttons and a search form submitted with Enter.
DUP_PAGE = """<!doctype html><html><head><title>Rows</title></head><body>
<ul><li>Milk <button class="add">Add</button></li>
<li>Eggs <button class="add">Add</button></li></ul>
<p id="cart"></p>
<form id="s"><input name="q" aria-label="Search"><button type="submit">Go</button></form>
<p id="res"></p>
<script>
  document.querySelectorAll(".add").forEach((b) => b.addEventListener("click", () => {
    document.getElementById("cart").textContent += b.parentElement.firstChild.textContent.trim();
  }));
  document.getElementById("s").addEventListener("submit", (e) => {
    e.preventDefault();
    document.getElementById("res").textContent += "[" + e.target.q.value + "]";
  });
</script></body></html>"""


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("site")
    (root / "index.html").write_text(PAGE, encoding="utf-8")
    (root / "dup.html").write_text(DUP_PAGE, encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/index.html"
    server.shutdown()


def _record(url: str) -> list[dict]:
    events: list[dict] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        Recorder(events.append, "data-testid").attach(context)
        page = context.new_page()
        page.goto(url)
        if url.endswith("dup.html"):
            page.locator(".add").nth(1).click()
            page.get_by_label("Search").click()
            page.keyboard.type("tea")
            page.keyboard.press("Enter")
            page.get_by_text("[tea]").wait_for()
            browser.close()
            return events
        page.get_by_test_id("username").click()
        page.keyboard.type("standard_user")
        page.get_by_test_id("password").click()
        page.keyboard.type("hunter2")
        page.get_by_test_id("sort").select_option("za")
        page.locator("#remember").check()
        page.get_by_test_id("login-button").click()
        page.get_by_text("Welcome standard_user").wait_for()
        browser.close()
    return events


def test_recorder_captures_actions_with_ranked_locators_and_no_secrets(site: str) -> None:
    events = _record(site)
    actions = actions_from_events(events, site)

    assert [a.type for a in actions] == ["goto", "fill", "fill", "select", "check", "click"]
    username, password, sort, remember, login = actions[1:]
    assert username.target.primary.strategy == "testid"
    assert [c.strategy for c in login.target.candidates][:2] == ["testid", "role"]
    assert remember.target.primary.strategy == "role"  # no test id -> role is next priority
    assert password.secret == "UI_PASSWORD"
    assert sort.value == "za"
    assert "hunter2" not in json.dumps(events)


def test_ambiguous_elements_and_enter_submit_replay_exactly(
    site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = site.replace("index.html", "dup.html")
    actions = actions_from_events(_record(url), url)

    assert [a.type for a in actions] == ["goto", "click", "fill", "press"]  # no implicit click
    add = actions[1].target.primary
    assert (add.strategy, add.name, add.nth) == ("role", "Add", 1)
    assert actions[2].target.primary.nth is None  # unique field

    project = create_project("dups", site.rsplit("/", 1)[0], "https://api.test", tmp_path)
    monkeypatch.setenv(PROJECT_DIR_ENV, str(project.path))
    data = Recording("dups", url, actions=actions).to_dict()
    data["actions"] += [
        {"type": "assert_count", "value": 2,
         "target": {"name": "adds", "candidates": [{"strategy": "css", "value": ".add"}]}},
        {"type": "assert_text", "value": "Eggs",
         "target": {"name": "cart", "candidates": [{"strategy": "css", "value": "#cart"}]}},
        {"type": "assert_text", "value": "[tea]",
         "target": {"name": "res", "candidates": [{"strategy": "css", "value": "#res"}]}},
    ]  # fmt: skip
    save_recording(project.recordings_dir / "dups.json", Recording.from_dict(data))

    get_settings.cache_clear()
    out = tmp_path / "run"
    ok = play(project.recordings_dir / "dups.json", out, "chromium", True, "instant", False, "qa")
    get_settings.cache_clear()
    events = [json.loads(line) for line in (out / "events.jsonl").read_text().splitlines()]
    summary = next(e for e in events if e["event"] == "summary")
    assert ok, summary["failure"]
    assert summary["healed"] == 0


def test_playback_runs_real_actions_and_reports_steps(
    site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project("demo", site.rsplit("/", 1)[0], "https://api.test", tmp_path)
    monkeypatch.setenv(PROJECT_DIR_ENV, str(project.path))
    monkeypatch.setenv("UI_PASSWORD", "from-env")
    actions = actions_from_events(_record(site), site)
    recording = Recording("login", site, actions=actions)
    data = recording.to_dict()
    msg = {"name": "msg", "candidates": [{"strategy": "css", "value": "#msg"}]}
    never = {"name": "never", "candidates": [{"strategy": "css", "value": "#never"}]}
    data["actions"] += [
        {"type": "assert_text", "value": "Welcome standard_user", "target": msg},
        {"type": "assert_text", "value": "Wrong text", "target": msg},
        {"type": "click", "target": never},
    ]
    save_recording(project.recordings_dir / "login.json", Recording.from_dict(data))

    get_settings.cache_clear()
    out = tmp_path / "run"
    ok = play(project.recordings_dir / "login.json", out, "chromium", True, "instant", True, "qa")
    get_settings.cache_clear()

    events = [json.loads(line) for line in (out / "events.jsonl").read_text().splitlines()]
    by_type = {}
    for e in events:
        by_type.setdefault(e["event"], []).append(e)
    summary = by_type["summary"][0]

    assert ok is False
    assert summary["passed"] == 7
    assert summary["failed"] == 1
    assert summary["skipped"] == 1
    assert summary["failure"]["step"] == 8
    assert summary["failure"]["category"] == "assertion"
    assert by_type["step_skipped"][0]["reason"] == "previous step failed"
    assert (out / "steps" / "002.png").is_file()
    inspection = next(e for e in by_type["inspection"] if e["step"] == 2)["inspection"]
    assert inspection[0]["unique"]
    assert inspection[0]["visible"]
