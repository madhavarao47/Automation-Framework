"""Playback engine: run a recording in a real browser and stream per-step results.

``python -m qa_framework.ui.player --recording recordings/x.json --out <dir>`` (cwd = project).
Writes ``<dir>/events.jsonl`` (step_started / step_passed / step_failed / step_skipped / summary),
``<dir>/network.jsonl`` and, when enabled, ``<dir>/steps/NNN.png`` screenshots.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect

from qa_framework.core.browser_factory import BrowserFactory
from qa_framework.core.config_manager import get_settings
from qa_framework.core.exceptions import BrowserError
from qa_framework.core.settings import project_root
from qa_framework.ui.executor import (
    StepError,
    VisualContext,
    VisualMismatchError,
    classify,
    inspect_locator,
    locate,
    perform,
    visual_check,
)
from qa_framework.ui.healing import Healer, HealingError
from qa_framework.ui.recorder import JsonlWriter, NetworkLog, redact_url
from qa_framework.ui.recording import Action, load_recording
from qa_framework.ui.visual import BASELINE_DIR

SPEEDS_MS = {"slow": 1500, "normal": 500, "fast": 100, "instant": 0}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _summary(action: Action, index: int) -> dict:
    return {
        "step": index,
        "type": action.type,
        "target": action.target.name if action.target else None,
        "locator": action.locator,
        "value": action.display_value(),
    }


class StepRunner:
    """Executes one step and writes its events; shared by playback and the debugger."""

    def __init__(
        self,
        page: Page,
        healer: Healer,
        visual_ctx: VisualContext,
        events: JsonlWriter,
        out: Path,
        screenshots: bool,
    ) -> None:
        self.page = page
        self.healer = healer
        self.visual_ctx = visual_ctx
        self.events = events
        self.out = out
        self.screenshots = screenshots
        if screenshots:
            (out / "steps").mkdir(parents=True, exist_ok=True)

    def skip(self, index: int, action: Action, reason: str) -> None:
        self.events.write(
            {"event": "step_skipped", **_summary(action, index), "reason": reason, "ts": _now()}
        )

    def run(self, index: int, action: Action) -> tuple[str, dict | None]:
        """Return (``passed`` | ``healed`` | ``failed``, failure details)."""
        page, events = self.page, self.events
        info = _summary(action, index)
        events.write({"event": "step_started", **info, "ts": _now()})
        step_start = time.monotonic()
        error: StepError | None = None
        heal = None
        visual = None
        try:
            if action.target is not None:
                # Inspection reports 0 matches if absent; perform() raises the real error.
                with contextlib.suppress(PlaywrightError):
                    locate(page, action).first.wait_for(state="attached", timeout=2000)
                inspection = inspect_locator(page, action)
                events.write(
                    {"event": "inspection", "step": index, "inspection": inspection, "ts": _now()}
                )
            if action.type == "assert_visual":
                visual = visual_check(page, action, self.visual_ctx, index)
            else:
                heal = perform(page, action, self.healer)
        except VisualMismatchError as exc:
            visual = exc.info
            error = exc
        except (PlaywrightError, AssertionError, StepError, HealingError) as exc:
            error = classify(exc, action)
        duration = round((time.monotonic() - step_start) * 1000)
        shot = None
        if self.screenshots and not page.is_closed():
            shot = f"steps/{index:03d}.png"
            try:
                page.screenshot(path=str(self.out / shot))
            except PlaywrightError:
                shot = None
        current_url = redact_url(page.url) if not page.is_closed() else None
        common = {**info, "duration_ms": duration, "screenshot": shot,
                  "url": current_url, "ts": _now()}  # fmt: skip
        if heal is not None:
            events.write({"event": "healed", "step": index, "heal": asdict(heal),
                          "message": heal.message(), "ts": _now()})  # fmt: skip
        if visual is not None:
            events.write({"event": "visual", "step": index, "visual": visual, "ts": _now()})
        if error:
            failure = {"step": index, "category": error.category, "message": str(error)}
            events.write({"event": "step_failed", **common, "error": failure})
            return "failed", failure
        events.write({"event": "step_passed", **common, "healed": heal is not None})
        return ("healed" if heal else "passed"), None


def open_session(
    out: Path, browser: str, headless: bool, environment: str | None, healing: bool
) -> tuple[BrowserFactory, Any, Page, Healer, VisualContext, Any]:
    """Launch the configured browser with network logging; raises BrowserError."""
    settings = get_settings(environment)
    ui = dataclasses.replace(settings.ui, browser=browser, headless=headless, slow_mo_ms=0)
    healer = Healer(
        dataclasses.replace(ui.healing, enabled=ui.healing.enabled and healing),
        ui.test_id_attribute,
        ui.default_timeout_ms,
    )
    factory = BrowserFactory(ui)
    factory.start()
    context = factory.new_context()
    NetworkLog(JsonlWriter(out / "network.jsonl")).attach(context)
    page = context.new_page()
    expect.set_options(timeout=ui.default_timeout_ms)
    return (
        factory,
        context,
        page,
        healer,
        VisualContext(project_root() / BASELINE_DIR, out, browser),
        ui,
    )


def play(
    recording_path: Path,
    out: Path,
    browser: str,
    headless: bool,
    speed: str,
    screenshots: bool,
    environment: str | None = None,
    healing: bool = True,
) -> bool:
    recording = load_recording(recording_path)
    events = JsonlWriter(out / "events.jsonl")
    started = time.monotonic()
    totals = {"total": len(recording.actions), "passed": 0, "healed": 0, "failed": 0, "skipped": 0}
    failure: dict | None = None
    try:
        factory, context, page, healer, visual_ctx, _ = open_session(
            out, browser, headless, environment, healing
        )
    except BrowserError as exc:
        failure = {"category": "browser_launch", "message": str(exc)}
        events.write({"event": "summary", "status": "failed", **totals, "duration_ms": 0,
                      "failure": failure, "ts": _now()})  # fmt: skip
        return False

    runner = StepRunner(page, healer, visual_ctx, events, out, screenshots)
    delay = SPEEDS_MS.get(speed, 500)
    try:
        for index, action in enumerate(recording.actions, 1):
            if failure or not action.enabled:
                totals["skipped"] += 1
                runner.skip(
                    index, action, "disabled" if not action.enabled else "previous step failed"
                )
                continue
            outcome, failure = runner.run(index, action)
            totals[outcome] += 1
            if outcome != "failed" and delay:
                page.wait_for_timeout(delay)  # playback pacing chosen by the tester
    finally:
        try:
            context.close()
        finally:
            factory.stop()
    status = "failed" if failure else "passed"
    events.write({"event": "summary", "status": status, **totals,
                  "duration_ms": round((time.monotonic() - started) * 1000),
                  "failure": failure, "ts": _now()})  # fmt: skip
    return failure is None


def main() -> None:
    parser = argparse.ArgumentParser(description="Play back a structured recording")
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--browser", default="chromium", choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--speed", default="normal", choices=tuple(SPEEDS_MS))
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--env", default=None)
    parser.add_argument("--no-healing", action="store_true", help="Disable auto-healing")
    args = parser.parse_args()
    ok = play(args.recording, args.out, args.browser, args.headless, args.speed,
              args.screenshots, args.env, healing=not args.no_healing)  # fmt: skip
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
