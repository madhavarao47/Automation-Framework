"""Step debugger: executes real Playwright actions one at a time under tester control.

``python -m qa_framework.ui.debugger --recording recordings/x.json --out <dir>`` (cwd = project).
Commands arrive one per line on stdin:

  step                execute the next step, then pause
  continue            run until a breakpoint, a failure or the end
  pause               pause after the step in progress
  skip                skip the next step without executing it
  breakpoints 3,7     replace the breakpoint set (pause *before* those steps)
  stop                close the browser and exit

Events (including ``debug_state``) are appended to ``<dir>/events.jsonl``; every executed step
is screenshotted to ``<dir>/steps/NNN.png``. A failed step is not skipped: ``step`` retries it.
"""

from __future__ import annotations

import argparse
import contextlib
import queue
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

from qa_framework.core.exceptions import BrowserError
from qa_framework.ui.player import StepRunner, open_session
from qa_framework.ui.recorder import JsonlWriter, redact_url
from qa_framework.ui.recording import load_recording

COMMANDS = ("step", "continue", "pause", "skip", "breakpoints", "stop")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def parse_breakpoints(text: str, total: int) -> set[int]:
    points = set()
    for part in text.replace(" ", "").split(","):
        if part.isdigit() and 1 <= int(part) <= total:
            points.add(int(part))
    return points


class Debugger:
    def __init__(self, runner: StepRunner, actions: list, events: JsonlWriter) -> None:
        self.runner = runner
        self.actions = actions
        self.events = events
        self.total = len(actions)
        self.next_step = 1
        self.status = "paused"  # paused | running | failed | finished | stopped
        self.breakpoints: set[int] = set()
        self.single_step = False
        self.resumed_at: int | None = None  # don't re-break on the step we just resumed from
        self.last_error: dict | None = None
        self.last_screenshot: str | None = None
        self.counts = {"passed": 0, "healed": 0, "failed": 0, "skipped": 0}

    def emit_state(self, reason: str = "") -> None:
        page = self.runner.page
        self.events.write({
            "event": "debug_state", "status": self.status, "next_step": self.next_step,
            "total": self.total, "breakpoints": sorted(self.breakpoints), "reason": reason,
            "url": redact_url(page.url) if not page.is_closed() else None,
            "last_error": self.last_error, "screenshot": self.last_screenshot,
            "counts": self.counts, "ts": _now(),
        })  # fmt: skip

    def handle(self, line: str) -> bool:
        """Apply a command; return False when the session must end."""
        command, _, argument = line.strip().partition(" ")
        if command == "stop":
            return False
        if command == "breakpoints":
            self.breakpoints = parse_breakpoints(argument, self.total)
            self.emit_state("breakpoints updated")
        elif command == "pause" and self.status == "running":
            self.single_step = True  # finish the current step, then pause
        elif command in ("step", "continue") and self.status in ("paused", "failed"):
            if self.next_step > self.total:
                return True
            self.status = "running"
            self.single_step = command == "step"
            self.resumed_at = self.next_step
            self.emit_state(command)
        elif (
            command == "skip"
            and self.status in ("paused", "failed")
            and self.next_step <= self.total
        ):
            self.runner.skip(self.next_step, self.actions[self.next_step - 1], "skipped by tester")
            self.counts["skipped"] += 1
            self.next_step += 1
            self.status = "finished" if self.next_step > self.total else "paused"
            self.last_error = None
            self.emit_state("skipped")
        return True

    def advance(self) -> None:
        """Run exactly one step while in the running state."""
        index = self.next_step
        if index > self.total:
            self.status = "finished"
            self.emit_state("end of recording")
            return
        if index in self.breakpoints and self.resumed_at != index:
            self.status = "paused"
            self.emit_state(f"breakpoint at step {index}")
            return
        self.resumed_at = None
        action = self.actions[index - 1]
        if not action.enabled:
            self.runner.skip(index, action, "disabled")
            self.counts["skipped"] += 1
            self.next_step += 1
        else:
            outcome, failure = self.runner.run(index, action)
            self.counts[outcome] += 1
            if self.runner.screenshots:
                self.last_screenshot = f"steps/{index:03d}.png"
            if outcome == "failed":
                self.status = "failed"
                self.last_error = failure
                self.emit_state(f"step {index} failed")
                return
            self.last_error = None
            self.next_step += 1
        if self.next_step > self.total:
            self.status = "finished"
            self.emit_state("end of recording")
        elif self.single_step:
            self.status = "paused"
            self.emit_state("step complete")


def _read_commands(commands: queue.Queue[str]) -> None:
    for line in sys.stdin:
        if line.strip():
            commands.put(line.strip())
    commands.put("stop")  # portal went away: never leave a browser behind


def debug(
    recording_path: Path,
    out: Path,
    browser: str,
    headless: bool,
    environment: str | None,
    healing: bool,
    breakpoints: str,
    commands: queue.Queue[str] | None = None,
) -> None:
    recording = load_recording(recording_path)
    events = JsonlWriter(out / "events.jsonl")
    try:
        factory, context, page, healer, visual_ctx, _ = open_session(
            out, browser, headless, environment, healing
        )
    except BrowserError as exc:
        events.write({"event": "debug_state", "status": "stopped", "reason": str(exc),
                      "last_error": {"category": "browser_launch", "message": str(exc)},
                      "ts": _now()})  # fmt: skip
        return
    runner = StepRunner(page, healer, visual_ctx, events, out, screenshots=True)
    session = Debugger(runner, recording.actions, events)
    session.breakpoints = parse_breakpoints(breakpoints, session.total)
    if commands is None:
        commands = queue.Queue()
        threading.Thread(target=_read_commands, args=(commands,), daemon=True).start()
    session.emit_state("ready")
    try:
        while True:
            if page.is_closed():
                break
            if session.status == "running":
                with contextlib.suppress(queue.Empty):
                    while True:
                        if not session.handle(commands.get_nowait()):
                            return
                session.advance()
                continue
            try:
                line = commands.get(timeout=0.5)
            except queue.Empty:
                continue
            if not session.handle(line):
                return
    finally:
        session.status = "stopped"
        with contextlib.suppress(PlaywrightError):
            session.emit_state("session ended")
        try:
            context.close()
        except PlaywrightError:
            pass
        finally:
            factory.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Step debugger for structured recordings")
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--browser", default="chromium", choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--env", default=None)
    parser.add_argument("--no-healing", action="store_true")
    parser.add_argument("--breakpoints", default="")
    args = parser.parse_args()
    debug(args.recording, args.out, args.browser, args.headless, args.env,
          not args.no_healing, args.breakpoints)  # fmt: skip


if __name__ == "__main__":
    main()
