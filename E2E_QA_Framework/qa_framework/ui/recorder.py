"""Structured recorder: a managed browser that streams captured actions as JSON lines.

Run as ``python -m qa_framework.ui.recorder --url ... --out <session_dir>``. Writes:

- ``events.jsonl``  one captured browser interaction per line (values of secret fields omitted)
- ``network.jsonl`` one observed request per line (no headers, cookies or bodies)
- ``status.json``   ``{"state": "recording" | "stopped", "url": <current page URL>}``

Recording ends when the browser window is closed or ``<session_dir>/stop`` appears.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.sync_api import BrowserContext, Request, Response, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.logger import mask_sensitive
from qa_framework.ui.recording import Target, to_locator
from qa_framework.ui.visual import stable_screenshot

JS_DIR = Path(__file__).resolve().parent / "js"
_SENSITIVE_QUERY = ("token", "key", "secret", "password", "auth", "session", "code", "sig")


def redact_url(url: str) -> str:
    """Mask query values whose names look sensitive."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    query = [
        (k, "***" if any(s in k.lower() for s in _SENSITIVE_QUERY) else v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


class JsonlWriter:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def write(self, record: dict[str, Any]) -> None:
        with self._lock, self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


class Recorder:
    """Attaches the capture scripts to a browser context and forwards events to ``sink``."""

    def __init__(self, sink: Callable[[dict[str, Any]], None], test_id_attribute: str) -> None:
        self._sink = sink
        self._config = {"testIdAttribute": test_id_attribute}
        self._pending_snapshots: list[dict[str, Any]] = []

    def attach(self, context: BrowserContext) -> None:
        context.add_init_script(script=f"window.__QA_CONFIG = {json.dumps(self._config)};")
        context.add_init_script(path=str(JS_DIR / "candidates.js"))
        context.add_init_script(path=str(JS_DIR / "recorder.js"))
        context.expose_binding("__qaRecord", self._on_event)
        context.on("page", self._watch_page)

    def _watch_page(self, page: Any) -> None:
        # Address-bar navigations send no Referer; link clicks, form posts and scripts do.
        typed = {"value": False}

        def on_request(request: Any) -> None:
            if request.is_navigation_request() and request.frame == page.main_frame:
                typed["value"] = not request.headers.get("referer")

        def on_navigated(frame: Any) -> None:
            if frame == page.main_frame:
                self._emit({"action": "navigate", "url": frame.url, "typed": typed["value"]})
                typed["value"] = False

        page.on("request", on_request)
        page.on("framenavigated", on_navigated)

    def _on_event(self, source: dict[str, Any], payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return
        if payload.get("action") == "assert_snapshot" and payload.get("target"):
            # Calling back into Playwright from a binding callback can deadlock: defer it.
            self._pending_snapshots.append(payload)
            return
        self._emit(payload)

    def flush_snapshots(self, page: Any) -> None:
        while self._pending_snapshots:
            payload = self._pending_snapshots.pop(0)
            try:
                target = Target.from_dict(payload["target"])
                payload["value"] = to_locator(page, target.primary).first.aria_snapshot(
                    timeout=3000
                )
            except (PlaywrightError, ConfigurationError) as exc:
                payload["note"] = f"snapshot not captured: {str(exc).splitlines()[0]}"
            self._emit(payload)

    def _emit(self, payload: dict[str, Any]) -> None:
        event = dict(payload)
        ts = event.pop("ts", None)
        event["timestamp"] = (
            datetime.fromtimestamp(ts / 1000, UTC) if ts else datetime.now(UTC)
        ).isoformat(timespec="milliseconds")
        if event.get("url"):
            event["url"] = redact_url(event["url"])
        if event.get("secret"):
            event.pop("value", None)
        self._sink(event)


class NetworkLog:
    """Request/response metadata only: never headers, cookies or bodies (Skill.md 9, tab 4)."""

    def __init__(self, writer: JsonlWriter) -> None:
        self._writer = writer

    def attach(self, context: BrowserContext) -> None:
        context.on("response", self._on_response)
        context.on("requestfailed", self._on_failed)

    def _record(self, request: Request, status: int | None, outcome: str) -> None:
        if request.url.startswith(("data:", "blob:")):
            return
        timing = request.timing or {}
        end = timing.get("responseEnd", -1)
        duration = round(end) if isinstance(end, int | float) and end >= 0 else None
        self._writer.write(
            {
                "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "method": request.method,
                "url": mask_sensitive(redact_url(request.url)),
                "status": status,
                "resource_type": request.resource_type,
                "duration_ms": duration,
                "outcome": outcome,
            }
        )

    def _on_response(self, response: Response) -> None:
        outcome = "ok" if response.status < 400 else "error"
        self._record(response.request, response.status, outcome)

    def _on_failed(self, request: Request) -> None:
        self._record(request, None, f"failed: {request.failure or 'unknown'}")


def _write_status(out: Path, state: str, url: str = "") -> None:
    (out / "status.json").write_text(json.dumps({"state": state, "url": url}), encoding="utf-8")


CAPTURE_REQUEST = "capture_request.json"


def _serve_capture(page: Any, out: Path) -> None:
    """Screenshot the page being recorded when the portal asks for it."""
    request_file = out / CAPTURE_REQUEST
    if not request_file.is_file():
        return
    request: dict[str, Any] = {"id": "unknown"}
    try:
        request = json.loads(request_file.read_text(encoding="utf-8"))
        request_file.unlink()
        target = out / "captures" / f"{request['id']}.png"
        stable_screenshot(page, target, full_page=bool(request.get("full_page", True)),
                          mask=request.get("mask") or [])  # fmt: skip
        result = {"ok": True, "url": redact_url(page.url), "title": page.title()}
    except (OSError, ValueError, KeyError, PlaywrightError) as exc:
        result = {"ok": False, "error": str(exc).splitlines()[0]}
    (out / "captures").mkdir(exist_ok=True)
    (out / "captures" / f"{request.get('id', 'unknown')}.json").write_text(
        json.dumps(result), encoding="utf-8"
    )


def record(
    url: str, out: Path, browser_name: str, test_id_attribute: str, width: int, height: int
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    events = JsonlWriter(out / "events.jsonl")
    network = JsonlWriter(out / "network.jsonl")
    stop_file = out / "stop"

    with sync_playwright() as playwright:
        playwright.selectors.set_test_id_attribute(test_id_attribute)
        browser = getattr(playwright, browser_name).launch(headless=False)
        context = browser.new_context(viewport={"width": width, "height": height})
        recorder = Recorder(events.write, test_id_attribute)
        recorder.attach(context)
        NetworkLog(network).attach(context)
        page = context.new_page()
        _write_status(out, "recording", url)
        try:
            page.goto(url)
            while not stop_file.exists() and context.pages:
                current = context.pages[-1]
                recorder.flush_snapshots(current)
                _serve_capture(current, out)
                _write_status(out, "recording", redact_url(current.url))
                # Pumps Playwright events (bindings, network) while waiting.
                current.wait_for_timeout(300)
        except PlaywrightError:
            pass  # window closed by the tester
        finally:
            _write_status(out, "stopped")
            with contextlib.suppress(PlaywrightError):
                browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="QA structured recorder")
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--browser", default="chromium", choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--test-id-attribute", default="data-testid")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    args = parser.parse_args()
    if not args.url.startswith(("http://", "https://")):
        parser.error("--url must be http(s)")
    record(args.url, args.out, args.browser, args.test_id_attribute, args.width, args.height)


if __name__ == "__main__":
    main()
