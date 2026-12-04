"""Starts and tracks recorder, playback and PyTest subprocesses for the portal.

Each run lives in ``<project>/reports/runs/<run_id>/`` with ``meta.json`` and ``output.log``;
test runs add ``report.html``/``allure-results``, playback adds ``events.jsonl``/``steps/``.
Structured recording sessions write to ``<project>/reports/recorder/<name>/``.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from qa_framework.api.collection import COLLECTIONS_DIR
from qa_framework.api.collection import validate_name as validate_collection_name
from qa_framework.core.settings import FRAMEWORK_ROOT, PROJECT_DIR_ENV, SUPPORTED_BROWSERS
from qa_framework.projects import Project
from qa_framework.ui.player import SPEEDS_MS
from qa_framework.ui.recording import validate_recording_name

RUN_ID_PATTERN = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
RECORDING_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]{0,49}$")
SLOW_MO_CHOICES = (0, 250, 500, 1000)
GRACEFUL_STOP_SECONDS = 10


@dataclass
class RunMeta:
    run_id: str
    project: str
    kind: str  # record | playback | ui | api | database
    title: str
    command: list[str]
    started_at: str
    status: str = "running"  # running | passed | failed | stopped | finished | interrupted
    exit_code: int | None = None
    finished_at: str | None = None
    has_report: bool = False
    extra: dict[str, str] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    """Terminate the process and its children (Playwright driver, browsers)."""
    if os.name == "nt":
        subprocess.run(  # noqa: S603
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],  # noqa: S607
            capture_output=True,
            check=False,
        )
    else:
        os.killpg(process.pid, signal.SIGTERM)


def _new_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"


class RunManager:
    def __init__(self) -> None:
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._stop_requested: set[str] = set()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ queries
    @staticmethod
    def run_dir(project: Project, run_id: str) -> Path:
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise ValueError("Invalid run id")
        return project.runs_dir / run_id

    def get(self, project: Project, run_id: str) -> RunMeta | None:
        meta_file = self.run_dir(project, run_id) / "meta.json"
        if not meta_file.is_file():
            return None
        meta = RunMeta(**json.loads(meta_file.read_text(encoding="utf-8")))
        if meta.status == "running" and not self.is_active(run_id):
            meta.status = "interrupted"  # portal restarted while this run was in progress
        return meta

    def is_active(self, run_id: str) -> bool:
        with self._lock:
            process = self._processes.get(run_id)
        return process is not None and process.poll() is None

    def active_recording(self, project: Project) -> RunMeta | None:
        for meta in self.history(project, ("record",), limit=5):
            if meta.status == "running":
                return meta
        return None

    def history(self, project: Project, kinds: tuple[str, ...], limit: int = 15) -> list[RunMeta]:
        if not project.runs_dir.is_dir():
            return []
        runs = []
        for run_path in sorted(project.runs_dir.iterdir(), reverse=True):
            meta = (
                self.get(project, run_path.name)
                if RUN_ID_PATTERN.fullmatch(run_path.name)
                else None
            )
            if meta and meta.kind in kinds:
                runs.append(meta)
            if len(runs) >= limit:
                break
        return runs

    def read_log(self, project: Project, run_id: str, offset: int = 0) -> tuple[str, int]:
        log_file = self.run_dir(project, run_id) / "output.log"
        if not log_file.is_file():
            return "", offset
        with log_file.open("rb") as handle:
            handle.seek(offset)
            chunk = handle.read(256_000)
        return chunk.decode("utf-8", errors="replace"), offset + len(chunk)

    # ------------------------------------------------------------------ commands
    def start_recording(self, project: Project, name: str, url: str, browser: str) -> RunMeta:
        if not RECORDING_NAME_PATTERN.fullmatch(name):
            raise ValueError("Recording name: lowercase letters, digits and underscores only")
        if browser not in SUPPORTED_BROWSERS:
            raise ValueError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        if not url.startswith(("http://", "https://")):
            raise ValueError("Start URL must be an http(s) URL")
        output = project.recordings_dir / f"test_{name}.py"
        if output.exists():
            raise ValueError(f"Recording '{output.name}' already exists; choose another name")
        project.recordings_dir.mkdir(parents=True, exist_ok=True)

        command = [
            sys.executable, "-m", "playwright", "codegen",
            "--target", "python-pytest",
            "--output", str(output),
            "--browser", browser,
            "--test-id-attribute", project.test_id_attribute,
            url,
        ]  # fmt: skip
        return self._start(
            project, "record", f"Record {output.name}", command,
            extra={"recording": output.name, "mode": "codegen"},
        )  # fmt: skip

    @staticmethod
    def session_dir(project: Project, name: str) -> Path:
        return project.path / "reports" / "recorder" / validate_recording_name(name)

    def start_structured_recording(
        self,
        project: Project,
        name: str,
        url: str,
        browser: str,
        on_exit: Callable[[RunMeta], None] | None = None,
    ) -> RunMeta:
        validate_recording_name(name)
        if browser not in SUPPORTED_BROWSERS:
            raise ValueError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        if not url.startswith(("http://", "https://")):
            raise ValueError("Target URL must be an http(s) URL")
        if self.active_recording(project):
            raise ValueError("A recording is already in progress for this project")
        session = self.session_dir(project, name)
        if session.exists():
            for leftover in ("events.jsonl", "network.jsonl", "status.json", "stop"):
                (session / leftover).unlink(missing_ok=True)
        session.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, "-m", "qa_framework.ui.recorder",
            "--url", url,
            "--out", str(session),
            "--browser", browser,
            "--test-id-attribute", project.test_id_attribute,
        ]  # fmt: skip
        return self._start(
            project, "record", f"Record {name}", command,
            extra={"recording": name, "mode": "structured", "url": url, "browser": browser},
            on_exit=on_exit,
        )  # fmt: skip

    def request_stop_recording(self, project: Project, run_id: str) -> bool:
        """Ask the recorder to close its browser and exit; force-kill if it does not."""
        meta = self.get(project, run_id)
        if meta is None or meta.kind != "record" or not self.is_active(run_id):
            return False
        if meta.extra.get("mode") != "structured":
            return self.stop(run_id)
        (self.session_dir(project, meta.extra["recording"]) / "stop").touch()

        def force() -> None:
            if self.is_active(run_id):
                self.stop(run_id)

        threading.Timer(GRACEFUL_STOP_SECONDS, force).start()
        return True

    def start_playback(
        self,
        project: Project,
        name: str,
        browser: str,
        headless: bool,
        speed: str,
        screenshots: bool,
        environment: str,
        healing: bool = True,
    ) -> RunMeta:
        validate_recording_name(name)
        recording = project.recordings_dir / f"{name}.json"
        if not recording.is_file():
            raise ValueError(f"Recording '{name}' has not been saved yet")
        if browser not in SUPPORTED_BROWSERS:
            raise ValueError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        if speed not in SPEEDS_MS:
            raise ValueError(f"Speed must be one of {tuple(SPEEDS_MS)}")
        if environment not in project.environments:
            raise ValueError(f"Unknown environment '{environment}'")
        run_id = _new_run_id()
        command = [
            sys.executable, "-m", "qa_framework.ui.player",
            "--recording", f"recordings/{name}.json",
            "--out", f"reports/runs/{run_id}",
            "--browser", browser,
            "--speed", speed,
            "--env", environment,
        ]  # fmt: skip
        if headless:
            command.append("--headless")
        if screenshots:
            command.append("--screenshots")
        if not healing:
            command.append("--no-healing")
        return self._start(
            project, "playback", f"Playback {name}", command, run_id=run_id,
            extra={"recording": name, "browser": browser, "speed": speed,
                   "healing": str(healing).lower()},
        )  # fmt: skip

    def start_debug(
        self,
        project: Project,
        name: str,
        browser: str,
        headless: bool,
        environment: str,
        healing: bool,
        breakpoints: list[int],
    ) -> RunMeta:
        validate_recording_name(name)
        if not (project.recordings_dir / f"{name}.json").is_file():
            raise ValueError(f"Recording '{name}' has not been saved yet")
        if browser not in SUPPORTED_BROWSERS:
            raise ValueError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        if environment not in project.environments:
            raise ValueError(f"Unknown environment '{environment}'")
        if any(m.status == "running" for m in self.history(project, ("debug",), limit=5)):
            raise ValueError("A debug session is already running; stop it first")
        run_id = _new_run_id()
        points = ",".join(str(int(b)) for b in breakpoints if int(b) > 0)
        command = [
            sys.executable, "-m", "qa_framework.ui.debugger",
            "--recording", f"recordings/{name}.json",
            "--out", f"reports/runs/{run_id}",
            "--browser", browser,
            "--env", environment,
            "--breakpoints", points,
        ]  # fmt: skip
        if headless:
            command.append("--headless")
        if not healing:
            command.append("--no-healing")
        return self._start(
            project, "debug", f"Debug {name}", command, run_id=run_id, interactive=True,
            extra={"recording": name, "browser": browser},
        )  # fmt: skip

    def send(self, run_id: str, line: str) -> bool:
        """Write one command line to an interactive run's stdin."""
        with self._lock:
            process = self._processes.get(run_id)
        if process is None or process.poll() is not None or process.stdin is None:
            return False
        try:
            process.stdin.write((line.strip() + "\n").encode())
            process.stdin.flush()
        except OSError:
            return False
        return True

    def stop_debug(self, run_id: str) -> bool:
        if not self.send(run_id, "stop"):
            return self.stop(run_id)

        def force() -> None:
            if self.is_active(run_id):
                self.stop(run_id)

        threading.Timer(GRACEFUL_STOP_SECONDS, force).start()
        return True

    def start_api_collection(self, project: Project, name: str, environment: str) -> RunMeta:
        validate_collection_name(name)
        if not (project.path / COLLECTIONS_DIR / f"{name}.json").is_file():
            raise ValueError(f"Collection '{name}' has not been saved yet")
        if environment not in project.environments:
            raise ValueError(f"Unknown environment '{environment}'")
        run_id = _new_run_id()
        command = [
            sys.executable, "-m", "qa_framework.api.runner",
            "--collection", f"{COLLECTIONS_DIR}/{name}.json",
            "--out", f"reports/runs/{run_id}",
            "--env", environment,
        ]  # fmt: skip
        return self._start(
            project, "api", f"Collection {name}", command, run_id=run_id,
            extra={"collection": name, "environment": environment},
        )  # fmt: skip

    def start_tests(
        self,
        project: Project,
        kind: str,
        title: str,
        targets: list[str],
        environment: str,
        browser: str | None = None,
        headed: bool = False,
        slow_mo_ms: int = 0,
    ) -> RunMeta:
        if environment not in project.environments:
            raise ValueError(f"Unknown environment '{environment}'")
        if browser is not None and browser not in SUPPORTED_BROWSERS:
            raise ValueError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        if slow_mo_ms not in SLOW_MO_CHOICES:
            raise ValueError("Invalid slow-motion value")

        run_id = _new_run_id()
        reports = f"reports/runs/{run_id}"
        command = [
            sys.executable, "-m", "pytest", *targets,
            "--env", environment,
            f"--html={reports}/report.html", "--self-contained-html",
            f"--alluredir={reports}/allure-results",
            "-p", "no:cacheprovider", "--color=no",
        ]  # fmt: skip
        if browser:
            command += ["--browser", browser]
        if headed:
            command.append("--headed")
        env = {"SLOW_MO_MS": str(slow_mo_ms)} if slow_mo_ms else {}
        return self._start(project, kind, title, command, run_id=run_id, env=env)

    def stop(self, run_id: str) -> bool:
        with self._lock:
            process = self._processes.get(run_id)
            if process is None or process.poll() is not None:
                return False
            self._stop_requested.add(run_id)
        _kill_tree(process)
        return True

    # ------------------------------------------------------------------ internals
    @staticmethod
    def process_env(project: Project, env: dict[str, str] | None = None) -> dict[str, str]:
        # Project .env files are loaded by the child only, never into the portal process.
        return {
            **os.environ,
            **(env or {}),
            PROJECT_DIR_ENV: str(project.path),
            "PYTHONUNBUFFERED": "1",
            # Engine importable even when the package is not pip-installed.
            "PYTHONPATH": os.pathsep.join(
                p for p in (str(FRAMEWORK_ROOT), os.environ.get("PYTHONPATH", "")) if p
            ),
        }

    def run_sync(
        self, project: Project, command: list[str], timeout: float
    ) -> subprocess.CompletedProcess[str]:
        """Short helper process (e.g. one API send); output is captured, not logged."""
        return subprocess.run(  # noqa: S603 - argument list built by the caller from validated values
            command, cwd=project.path, env=self.process_env(project), capture_output=True,
            text=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL,
        )  # fmt: skip

    def _start(
        self,
        project: Project,
        kind: str,
        title: str,
        command: list[str],
        run_id: str | None = None,
        env: dict[str, str] | None = None,
        extra: dict[str, str] | None = None,
        on_exit: Callable[[RunMeta], None] | None = None,
        interactive: bool = False,
    ) -> RunMeta:
        run_id = run_id or _new_run_id()
        run_dir = self.run_dir(project, run_id)
        run_dir.mkdir(parents=True)
        meta = RunMeta(
            run_id=run_id,
            project=project.name,
            kind=kind,
            title=title,
            command=[Path(command[0]).name, *command[1:]],
            started_at=_now(),
            extra=extra or {},
        )
        self._write(run_dir, meta)

        process_env = self.process_env(project, env)
        log = (run_dir / "output.log").open("wb")
        try:
            # Argument list (no shell); every user-supplied value was validated by the caller.
            process = subprocess.Popen(  # noqa: S603
                command,
                cwd=project.path,
                env=process_env,
                stdin=subprocess.PIPE if interactive else subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                # Own process group on POSIX so stop() can signal the whole tree.
                start_new_session=os.name != "nt",
            )
        except OSError as exc:
            log.write(f"Failed to start: {exc}\n".encode())
            log.close()
            meta.status, meta.finished_at = "failed", _now()
            self._write(run_dir, meta)
            return meta

        with self._lock:
            self._processes[run_id] = process
        threading.Thread(
            target=self._wait, args=(process, log, run_dir, meta, on_exit), daemon=True
        ).start()
        return meta

    def _wait(
        self,
        process: subprocess.Popen[bytes],
        log,
        run_dir: Path,
        meta: RunMeta,
        on_exit: Callable[[RunMeta], None] | None = None,
    ) -> None:
        exit_code = process.wait()
        log.close()
        with self._lock:
            self._processes.pop(meta.run_id, None)
            stopped = meta.run_id in self._stop_requested
            self._stop_requested.discard(meta.run_id)

        meta.exit_code, meta.finished_at = exit_code, _now()
        meta.has_report = (run_dir / "report.html").is_file()
        if stopped:
            meta.status = "stopped"
        elif meta.kind in ("record", "debug"):
            meta.status = "finished" if exit_code == 0 else "failed"
        else:
            # PyTest/player: 0 = all passed; everything else is a failure.
            meta.status = "passed" if exit_code == 0 else "failed"
        if on_exit is not None:
            try:
                on_exit(meta)
            except Exception as exc:
                meta.extra["finalize_error"] = str(exc)
        self._write(run_dir, meta)

    @staticmethod
    def _write(run_dir: Path, meta: RunMeta) -> None:
        (run_dir / "meta.json").write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")
