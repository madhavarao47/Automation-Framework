"""Step debugger tests: real Playwright actions under step/continue/pause/skip/breakpoints."""

from __future__ import annotations

import functools
import json
import queue
import threading
import time
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from portal import app as portal_app
from portal.runner import RunManager
from qa_framework import projects
from qa_framework.core.config_manager import get_settings
from qa_framework.core.settings import PROJECT_DIR_ENV
from qa_framework.projects import Project, create_project
from qa_framework.ui.debugger import debug, parse_breakpoints
from qa_framework.ui.recording import Action, Candidate, Recording, Target, save_recording

PAGE = """<!doctype html><html><body>
<input data-testid="name"><button data-testid="go"
  onclick="document.getElementById('out').textContent =
    'Hi ' + document.querySelector('[data-testid=name]').value">Go</button>
<p id="out"></p></body></html>"""


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Project]:
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(PAGE, "utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path / "projects")
    created = create_project("dbg", url.rsplit("/", 1)[0], url, tmp_path / "projects")
    monkeypatch.setenv(PROJECT_DIR_ENV, str(created.path))
    get_settings.cache_clear()

    def target(testid: str) -> Target:
        return Target(testid, [Candidate("testid", testid)], {"tag": "input"})

    out = Target("out", [Candidate("css", "#out")], {"tag": "p"})
    save_recording(created.recordings_dir / "flow.json", Recording("flow", url, actions=[
        Action("goto", url=url, value=url),
        Action("fill", target=target("name"), value="Ada"),
        Action("click", target=target("go")),
        Action("assert_text", target=out, value="Hi Ada"),
        Action("assert_text", target=out, value="Wrong"),
    ]))  # fmt: skip
    yield created
    get_settings.cache_clear()
    server.shutdown()


def test_parse_breakpoints_ignores_invalid_values() -> None:
    assert parse_breakpoints("1, 3,x,0,99,3", 5) == {1, 3}


class Session:
    """Drives an in-process debugger through its command queue."""

    def __init__(self, project: Project, out: Path, breakpoints: str = "") -> None:
        self.out = out
        self.commands: queue.Queue[str] = queue.Queue()
        self.thread = threading.Thread(target=debug, args=(
            project.recordings_dir / "flow.json", out, "chromium", True, "qa", True,
            breakpoints, self.commands))  # fmt: skip
        self.thread.start()

    def events(self) -> list[dict]:
        path = self.out / "events.jsonl"
        if not path.is_file():
            return []
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]

    def state(self) -> dict | None:
        return next((e for e in reversed(self.events()) if e["event"] == "debug_state"), None)

    def wait(self, status: str, next_step: int | None = None, timeout: float = 60) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            st = self.state()
            if (
                st
                and st["status"] == status
                and (next_step is None or st["next_step"] == next_step)
            ):
                return st
            time.sleep(0.1)
        raise AssertionError(
            f"Timed out waiting for {status}/{next_step}; last state {self.state()}"
        )

    def send(self, command: str) -> None:
        self.commands.put(command)


def test_step_breakpoint_failure_retry_skip_and_stop(project: Project, tmp_path: Path) -> None:
    s = Session(project, tmp_path / "run", breakpoints="3")
    try:
        s.wait("paused", 1)
        s.send("step")  # goto
        s.wait("paused", 2)
        s.send("continue")  # fill, then pause *before* breakpoint step 3
        st = s.wait("paused", 3)
        assert st["reason"] == "breakpoint at step 3"
        assert st["screenshot"] == "steps/002.png"
        s.send("breakpoints 5")
        s.send("continue")  # runs 3 and 4, pauses before 5
        st = s.wait("paused", 5)
        assert st["counts"]["passed"] == 4
        s.send("step")  # wrong assertion fails, debugger stays on step 5
        st = s.wait("failed", 5)
        assert st["last_error"]["category"] == "assertion"
        s.send("step")  # retry fails again (real execution, not a fake status)
        time.sleep(0.5)
        st = s.wait("failed", 5)
        assert st["counts"]["failed"] == 2
        s.send("skip")
        st = s.wait("finished", 6)
        assert st["counts"]["skipped"] == 1
    finally:
        s.send("stop")
        s.thread.join(timeout=30)
    assert not s.thread.is_alive()
    assert s.state()["status"] == "stopped"
    kinds = [e["event"] for e in s.events()]
    assert kinds.count("step_passed") == 4
    assert (tmp_path / "run" / "steps" / "004.png").is_file()


def test_pause_interrupts_continue(project: Project, tmp_path: Path) -> None:
    s = Session(project, tmp_path / "run")
    try:
        s.wait("paused", 1)
        s.send("continue")
        s.wait("running")
        s.send("pause")
        deadline = time.monotonic() + 60
        while (st := s.state())["status"] != "paused":
            assert time.monotonic() < deadline, st
            time.sleep(0.1)
        assert 1 < st["next_step"] <= 5
    finally:
        s.send("stop")
        s.thread.join(timeout=30)


@pytest.fixture
def client(project: Project) -> Iterator[FlaskClient]:
    runs = RunManager()
    yield portal_app.create_app(runs).test_client()
    for meta in runs.history(project, ("debug",)):
        runs.stop(meta.run_id)


def post(client: FlaskClient, path: str, body: dict | None = None):
    return client.post(path, data=json.dumps(body or {}), content_type="application/json",
                       headers={"Origin": "http://localhost"})  # fmt: skip


def test_portal_debug_session_end_to_end(client: FlaskClient, project: Project) -> None:
    start = post(client, "/api/p/dbg/ui/recordings/flow/debug/start",
                 {"headless": True, "breakpoints": [3]})  # fmt: skip
    assert start.status_code == 200, start.get_json()
    run_id = start.get_json()["run"]["run_id"]

    def state() -> dict | None:
        events = client.get(f"/api/p/dbg/ui/runs/{run_id}").get_json()["events"]
        return next((e for e in reversed(events) if e["event"] == "debug_state"), None)

    def wait(status: str, step: int) -> dict:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            st = state()
            if st and st["status"] == status and st["next_step"] == step:
                return st
            time.sleep(0.2)
        raise AssertionError(state())

    wait("paused", 1)
    assert (
        post(client, "/api/p/dbg/ui/recordings/flow/debug/start", {"headless": True}).status_code
        == 400
    )
    assert (
        post(client, f"/api/p/dbg/ui/debug/{run_id}/command", {"command": "rm -rf"}).status_code
        == 400
    )
    post(client, f"/api/p/dbg/ui/debug/{run_id}/command", {"command": "continue"})
    wait("paused", 3)
    assert client.get(f"/api/p/dbg/ui/runs/{run_id}/steps/2.png").status_code == 200
    post(client, f"/api/p/dbg/ui/debug/{run_id}/command", {"command": "stop"})
    deadline = time.monotonic() + 30
    while client.get(f"/api/p/dbg/ui/runs/{run_id}").get_json()["run"]["status"] == "running":
        assert time.monotonic() < deadline
        time.sleep(0.2)
    assert client.get(f"/api/p/dbg/ui/runs/{run_id}").get_json()["run"]["status"] == "finished"
