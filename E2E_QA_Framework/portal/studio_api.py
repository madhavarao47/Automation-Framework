"""JSON API behind the UI Studio page (all routes are project-scoped)."""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, Response, abort, jsonify, request, send_file

from portal.runner import RunManager, RunMeta
from portal.studio import RecordingStore, read_jsonl
from portal.visual_store import VisualStore
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import SUPPORTED_BROWSERS
from qa_framework.projects import Project, get_project
from qa_framework.ui.codegen import SUPPORTED_OUTPUTS, CodeOptions, generate_test
from qa_framework.ui.debugger import COMMANDS as DEBUG_COMMANDS
from qa_framework.ui.player import SPEEDS_MS
from qa_framework.ui.recording import validate_recording_name
from qa_framework.ui.review import review

LANGUAGES = [
    {"value": "python", "label": "Python", "enabled": True},
    {"value": "typescript", "label": "TypeScript (not available yet)", "enabled": False},
    {"value": "javascript", "label": "JavaScript (not available yet)", "enabled": False},
]
FRAMEWORKS = [
    {"value": "pytest", "label": "Pytest (Recommended)", "enabled": True},
    {"value": "playwright-test", "label": "Playwright Test (not available yet)", "enabled": False},
    {"value": "jest", "label": "Jest (not available yet)", "enabled": False},
    {"value": "mocha", "label": "Mocha (not available yet)", "enabled": False},
]


def create_studio_blueprint(runs: RunManager) -> Blueprint:
    bp = Blueprint("studio", __name__, url_prefix="/api/p/<name>/ui")

    def project_of(name: str) -> Project:
        try:
            return get_project(name)
        except ConfigurationError:
            abort(404)

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def options(data: dict[str, Any]) -> CodeOptions:
        return CodeOptions(
            comments=bool(data.get("comments", True)),
            pretty=bool(data.get("pretty", True)),
            healing=bool(data.get("healing_code", False)),
        )

    def query_options() -> CodeOptions:
        return CodeOptions(
            comments=request.args.get("comments", "1") == "1",
            pretty=request.args.get("pretty", "1") == "1",
            healing=request.args.get("healing_code", "0") == "1",
        )

    def run_of(project: Project, run_id: str) -> RunMeta:
        try:
            meta = runs.get(project, run_id)
        except ValueError:
            abort(404)
        if meta is None:
            abort(404)
        return meta

    @bp.errorhandler(ConfigurationError)
    @bp.errorhandler(ValueError)
    def bad_request(exc: Exception) -> tuple[Response, int]:
        return jsonify(error=str(exc)), 400

    # ------------------------------------------------------------------ state
    @bp.get("/state")
    def state(name: str) -> Response:
        project = project_of(name)
        store = RecordingStore(project)
        active = runs.active_recording(project)
        return jsonify(
            recordings=store.summaries(),
            legacy=store.legacy_scripts(),
            active_recording=active.__dict__ if active else None,
            playbacks=[m.__dict__ for m in runs.history(project, ("playback",), limit=10)],
            debug_sessions=[m.__dict__ for m in runs.history(project, ("debug",), limit=3)],
            config={
                "base_url": project.ui_base_url,
                "browsers": SUPPORTED_BROWSERS,
                "environments": project.environments,
                "speeds": {k: v for k, v in SPEEDS_MS.items()},
                "languages": LANGUAGES,
                "frameworks": FRAMEWORKS,
                "supported": [list(pair) for pair in SUPPORTED_OUTPUTS],
                "test_id_attribute": project.test_id_attribute,
            },
        )

    # ------------------------------------------------------------------ recording sessions
    @bp.post("/record/start")
    def record_start(name: str) -> Response:
        project = project_of(name)
        data = body()
        recording = validate_recording_name(str(data.get("name", "")).strip().lower())
        store = RecordingStore(project)
        if store.path(recording).exists() and not data.get("overwrite"):
            raise ConfigurationError(
                f"Recording '{recording}' already exists. Choose another name or confirm overwrite."
            )
        if (
            project.recordings_dir / f"test_{recording}.py"
        ).exists() and recording not in store.names():
            raise ConfigurationError(f"A native script test_{recording}.py already uses this name")
        url = str(data.get("url") or project.ui_base_url).strip()
        browser = str(data.get("browser", "chromium"))

        def finalize(meta: RunMeta) -> None:
            session = runs.session_dir(project, recording)
            if store.session_events(session):
                store.finalize_session(session, recording, url, browser)
                meta.extra["saved"] = "true"

        meta = runs.start_structured_recording(project, recording, url, browser, on_exit=finalize)
        return jsonify(run=meta.__dict__)

    @bp.post("/record/stop")
    def record_stop(name: str) -> Response:
        project = project_of(name)
        run_id = str(body().get("run_id", ""))
        run_of(project, run_id)
        return jsonify(stopping=runs.request_stop_recording(project, run_id))

    @bp.get("/record/live/<run_id>")
    def record_live(name: str, run_id: str) -> Response:
        project = project_of(name)
        meta = run_of(project, run_id)
        recording = meta.extra.get("recording", "")
        session = runs.session_dir(project, recording)
        store = RecordingStore(project)
        live = store.build_from_session(
            session, recording, meta.extra.get("url", project.ui_base_url),
            meta.extra.get("browser", "chromium"),
        )  # fmt: skip
        status_file = session / "status.json"
        status = {}
        if status_file.is_file():
            try:
                status = json.loads(status_file.read_text(encoding="utf-8"))
            except ValueError:
                status = {}
        return jsonify(
            run=meta.__dict__,
            current_url=status.get("url", ""),
            recording=live.to_dict(),
            code=generate_test(live, CodeOptions(pretty=False)),
            network_count=len(read_jsonl(session / "network.jsonl")),
            saved=store.path(recording).exists() and meta.status != "running",
        )

    # ------------------------------------------------------------------ recordings CRUD
    @bp.get("/recordings/<rec>")
    def recording_get(name: str, rec: str) -> Response:
        store = RecordingStore(project_of(name))
        recording = store.load(rec)
        opts = query_options()
        return jsonify(
            recording=recording.to_dict(),
            code=store.preview(recording, opts),
            review=review(recording),
        )

    @bp.post("/recordings/<rec>/save")
    def recording_save(name: str, rec: str) -> Response:
        store = RecordingStore(project_of(name))
        data = body()
        start_url = data.get("start_url") or store.load(rec).start_url
        updated = store.update(rec, {"actions": data.get("actions", []), "start_url": start_url})
        return jsonify(recording=updated.to_dict())

    @bp.post("/recordings/<rec>/delete")
    def recording_delete(name: str, rec: str) -> Response:
        RecordingStore(project_of(name)).delete(rec)
        return jsonify(deleted=rec)

    @bp.post("/recordings/<rec>/generate")
    def recording_generate(name: str, rec: str) -> Response:
        data = body()
        store = RecordingStore(project_of(name))
        written = store.generate(rec, options(data))
        if data.get("pom"):
            written += store.convert_to_pom(rec, options(data))
        return jsonify(written=written)

    @bp.post("/recordings/<rec>/pom")
    def recording_pom(name: str, rec: str) -> Response:
        store = RecordingStore(project_of(name))
        return jsonify(written=store.convert_to_pom(rec, options(body())))

    @bp.get("/recordings/<rec>/export")
    def recording_export(name: str, rec: str) -> Response:
        content = RecordingStore(project_of(name)).export(rec)
        return Response(
            content,
            mimetype="application/json",
            headers={"Content-Disposition": f'attachment; filename="{rec}.json"'},
        )

    @bp.get("/recordings/<rec>/download")
    def recording_download(name: str, rec: str) -> Response:
        store = RecordingStore(project_of(name))
        opts = query_options()
        return Response(
            store.download_zip(rec, opts),
            mimetype="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{rec}_project.zip"'},
        )

    @bp.post("/recordings/import")
    def recording_import(name: str) -> Response:
        data = body()
        payload = data.get("recording")
        if not isinstance(payload, dict):
            raise ConfigurationError("Import expects a recording JSON object")
        new_name = str(data.get("name") or "").strip().lower() or None
        recording = RecordingStore(project_of(name)).import_recording(payload, new_name)
        return jsonify(recording=recording.to_dict())

    # ------------------------------------------------------------------ playback & validation
    @bp.post("/recordings/<rec>/play")
    def recording_play(name: str, rec: str) -> Response:
        project = project_of(name)
        data = body()
        meta = runs.start_playback(
            project, rec,
            browser=str(data.get("browser", "chromium")),
            headless=bool(data.get("headless", False)),
            speed=str(data.get("speed", "normal")),
            screenshots=bool(data.get("screenshots", True)),
            environment=str(data.get("environment", "qa")),
            healing=bool(data.get("healing", True)),
        )  # fmt: skip
        return jsonify(run=meta.__dict__)

    @bp.post("/recordings/<rec>/heal/accept")
    def recording_accept_heal(name: str, rec: str) -> Response:
        """Apply a heal observed in a playback run to the recording (tester-approved)."""
        project = project_of(name)
        data = body()
        run_id, step = str(data.get("run_id", "")), int(data.get("step", 0))
        meta = run_of(project, run_id)
        if meta.extra.get("recording") != rec:
            raise ConfigurationError("That run did not play this recording")
        heal = next(
            (e["heal"] for e in read_jsonl(runs.run_dir(project, run_id) / "events.jsonl")
             if e.get("event") == "healed" and e.get("step") == step),
            None,
        )  # fmt: skip
        if heal is None:
            raise ConfigurationError(f"No heal recorded for step {step} in run {run_id}")
        updated = RecordingStore(project).accept_heal(rec, step, heal)
        return jsonify(recording=updated.to_dict())

    @bp.post("/recordings/<rec>/run-test")
    def recording_run_test(name: str, rec: str) -> Response:
        """Validate generated code by running it with pytest (Skill.md 10, step 5)."""
        project = project_of(name)
        data = body()
        validate_recording_name(rec)
        target = (f"tests/ui/recorded/test_{rec}.py" if data.get("pom")
                  else f"recordings/test_{rec}.py")  # fmt: skip
        if not (project.path / target).is_file():
            raise ConfigurationError(f"{target} has not been generated yet")
        meta = runs.start_tests(
            project, kind="ui", title=target, targets=[target],
            environment=str(data.get("environment", "qa")),
            browser=str(data.get("browser", "chromium")),
            headed=not bool(data.get("headless", False)),
        )  # fmt: skip
        return jsonify(run=meta.__dict__)

    @bp.get("/runs/<run_id>")
    def run_detail(name: str, run_id: str) -> Response:
        project = project_of(name)
        meta = run_of(project, run_id)
        run_dir = runs.run_dir(project, run_id)
        events = read_jsonl(run_dir / "events.jsonl")
        summary = next((e for e in reversed(events) if e.get("event") == "summary"), None)
        log, _ = runs.read_log(project, run_id)
        return jsonify(
            run=meta.__dict__,
            events=[e for e in events if e.get("event") != "summary"],
            summary=summary,
            log_tail=log[-4000:],
        )

    @bp.get("/runs/<run_id>/steps/<int:step>.png")
    def run_screenshot(name: str, run_id: str, step: int) -> Response:
        project = project_of(name)
        run_of(project, run_id)
        image = runs.run_dir(project, run_id) / "steps" / f"{step:03d}.png"
        if not image.is_file():
            abort(404)
        return send_file(image, mimetype="image/png")

    # ------------------------------------------------------------------ network & config
    @bp.get("/network")
    def network(name: str) -> Response:
        project = project_of(name)
        source = request.args.get("source", "")
        if source.startswith("run:"):
            run_of(project, source[4:])
            path = runs.run_dir(project, source[4:]) / "network.jsonl"
        elif source.startswith("recording:"):
            path = runs.session_dir(project, source[10:]) / "network.jsonl"
        else:
            raise ConfigurationError("source must be run:<id> or recording:<name>")
        return jsonify(requests=read_jsonl(path))

    @bp.get("/config-files")
    def config_files(name: str) -> Response:
        return jsonify(files=RecordingStore(project_of(name)).config_files())

    # ------------------------------------------------------------------ debugger
    def breakpoint_list(value: Any) -> list[int]:
        if not isinstance(value, list) or len(value) > 500:
            raise ConfigurationError("breakpoints must be a list of step numbers")
        try:
            return sorted({int(v) for v in value if int(v) > 0})
        except (TypeError, ValueError) as exc:
            raise ConfigurationError("breakpoints must be integers") from exc

    @bp.post("/recordings/<rec>/debug/start")
    def debug_start(name: str, rec: str) -> Response:
        project = project_of(name)
        data = body()
        meta = runs.start_debug(
            project, rec,
            browser=str(data.get("browser", "chromium")),
            headless=bool(data.get("headless", False)),
            environment=str(data.get("environment", "qa")),
            healing=bool(data.get("healing", True)),
            breakpoints=breakpoint_list(data.get("breakpoints", [])),
        )  # fmt: skip
        return jsonify(run=meta.__dict__)

    @bp.post("/debug/<run_id>/command")
    def debug_command(name: str, run_id: str) -> Response:
        project = project_of(name)
        meta = run_of(project, run_id)
        if meta.kind != "debug":
            raise ConfigurationError("Not a debug session")
        data = body()
        command = str(data.get("command", ""))
        if command not in DEBUG_COMMANDS:
            raise ConfigurationError(f"Unknown debugger command '{command}'")
        if command == "stop":
            return jsonify(sent=runs.stop_debug(run_id))
        if command == "breakpoints":
            command = "breakpoints " + ",".join(map(str, breakpoint_list(data.get("breakpoints"))))
        if not runs.send(run_id, command):
            raise ConfigurationError("The debug session is no longer running")
        return jsonify(sent=True)

    # ------------------------------------------------------------------ visual regression
    def number(data: dict[str, Any], key: str, default: float) -> float:
        try:
            return float(data.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigurationError(f"{key} must be a number") from exc

    @bp.get("/visual")
    def visual_list(name: str) -> Response:
        return jsonify(**VisualStore(project_of(name)).listing())

    @bp.post("/visual/capture")
    def visual_capture(name: str) -> Response:
        project = project_of(name)
        data = body()
        store = VisualStore(project)
        full_page = bool(data.get("full_page", True))
        if data.get("from_recording"):
            active = runs.active_recording(project)
            if active is None or active.extra.get("mode") != "structured":
                raise ConfigurationError("No structured recording is running")
            session = runs.session_dir(project, active.extra["recording"])
            item = store.capture_recording(session, str(data.get("name", "")),
                                           active.extra.get("browser", "chromium"),
                                           full_page, data.get("mask"))  # fmt: skip
        else:
            item = store.capture_url(
                str(data.get("url") or project.ui_base_url), str(data.get("name", "")),
                str(data.get("browser", "chromium")), full_page, data.get("mask"),
            )  # fmt: skip
        return jsonify(capture=item)

    @bp.post("/visual/baseline")
    def visual_baseline(name: str) -> Response:
        project = project_of(name)
        data = body()
        item = VisualStore(project).save_baseline(
            str(data.get("source", "")), str(data.get("name", "")).strip().lower(),
            project.runs_dir, str(data.get("recording", ""))[:50],
        )  # fmt: skip
        return jsonify(baseline=item)

    @bp.post("/visual/compare")
    def visual_compare(name: str) -> Response:
        project = project_of(name)
        data = body()
        result = VisualStore(project).compare(
            str(data.get("source", "")), str(data.get("baseline", "")), project.runs_dir,
            number(data, "pixel_threshold", 0.1), number(data, "max_diff_percent", 0.1),
        )  # fmt: skip
        return jsonify(result=result)

    @bp.post("/visual/baselines/<key>/delete")
    def visual_delete_baseline(name: str, key: str) -> Response:
        VisualStore(project_of(name)).delete_baseline(key)
        return jsonify(deleted=key)

    @bp.post("/visual/clear")
    def visual_clear(name: str) -> Response:
        return jsonify(removed=VisualStore(project_of(name)).clear())

    @bp.get("/visual/<kind>/<item_id>.png")
    def visual_file(name: str, kind: str, item_id: str) -> Response:
        try:
            path = VisualStore(project_of(name)).file(kind, item_id)
        except ConfigurationError:
            abort(404)
        return send_file(path, mimetype="image/png", max_age=0)

    @bp.get("/runs/<run_id>/visual/<int:step>-<kind>.png")
    def run_visual_file(name: str, run_id: str, step: int, kind: str) -> Response:
        project = project_of(name)
        run_of(project, run_id)
        if kind not in ("actual", "diff"):
            abort(404)
        image = runs.run_dir(project, run_id) / "visual" / f"{step:03d}-{kind}.png"
        if not image.is_file():
            abort(404)
        return send_file(image, mimetype="image/png")

    return bp
