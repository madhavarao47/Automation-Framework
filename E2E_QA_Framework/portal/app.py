"""Flask application for the unified QA portal (binds to localhost only)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.wrappers import Response

from portal import stats
from portal.api_studio import create_api_studio_blueprint
from portal.runner import SLOW_MO_CHOICES, RunManager, RunMeta
from portal.studio_api import create_studio_blueprint
from portal.visual_store import VisualStore
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import SUPPORTED_BROWSERS
from qa_framework.projects import Project, create_project, get_project, list_projects

# module -> (title, test folders, run kinds shown in its history)
MODULES: dict[str, dict[str, Any]] = {
    "ui": {"title": "UI", "layers": ("ui", "e2e"), "kinds": ("record", "playback", "debug", "ui")},
    "api": {"title": "API", "layers": ("api",), "kinds": ("api",)},
    "database": {
        "title": "Database",
        "layers": ("database", "integration"),
        "kinds": ("database",),
    },
    "mobile": {"title": "Mobile", "layers": ("mobile",), "kinds": ("mobile",)},
}

# Every module follows the same workflow; empty stages are simply not shown.
STAGES = ("Overview", "Create", "Run", "Maintain", "Configure")


@dataclass(frozen=True)
class SectionPage:
    key: str
    label: str
    template: str
    stage: str
    purpose: str
    next: str | None = None  # page key suggested after this one


MODULE_PAGES: dict[str, list[SectionPage]] = {
    "ui": [
        SectionPage("dashboard", "Dashboard", "dash_ui.html", "Overview",
                    "Health of the UI suite: progress checklist, pass rates, locator quality "
                    "and trends.", "studio"),
        SectionPage("studio", "Record & Play Studio", "ui.html", "Create",
                    "Record a browser flow, add assertions, play or debug it, then generate PyTest "
                    "and page objects.", "suites"),
        SectionPage("suites", "Run Suites", "suites.html", "Run",
                    "Run generated, page-object and E2E PyTest suites with HTML and Allure "
                    "reports.", "runs"),
        SectionPage("runs", "Run History", "runs.html", "Run",
                    "Every recording, playback, debug and suite run with logs and reports.",
                    "healing"),
        SectionPage("healing", "Healing Log", "healing.html", "Maintain",
                    "Locators that were auto-healed: review them and update recordings or "
                    "page objects.", "visual"),
        SectionPage("visual", "Visual Baselines", "visual.html", "Maintain",
                    "Approved screenshots used by visual checks; refresh them when the UI "
                    "changes on purpose."),
        SectionPage("environments", "Environments", "environments.html", "Configure",
                    "Base URL, browser and tracing per environment (from config/, secrets "
                    "stay in .env)."),
    ],
    "api": [
        SectionPage("dashboard", "Dashboard", "dash_api.html", "Overview",
                    "Health of the API suite: progress checklist, pass rates, response times "
                    "and coverage.", "studio"),
        SectionPage("studio", "API Studio", "api.html", "Create",
                    "Build request collections with assertions and chaining; send, run, and "
                    "generate PyTest or REST Assured suites.", "suites"),
        SectionPage("schemas", "JSON Schemas", "schemas.html", "Create",
                    "Response contracts used by schema assertions; create them from a "
                    "response in API Studio.", "studio"),
        SectionPage("suites", "Run Suites", "suites.html", "Run",
                    "Run hand-written and generated PyTest API suites against an "
                    "environment.", "runs"),
        SectionPage("runs", "Run History", "runs.html", "Run",
                    "Every collection and suite run with logs and reports."),
        SectionPage("environments", "Environments", "environments.html", "Configure",
                    "API base URL, timeouts and response-time limits per environment."),
    ],
    "database": [
        SectionPage("dashboard", "Dashboard", "dash_database.html", "Overview",
                    "Health of the database suites and which environments have a database "
                    "enabled.", "suites"),
        SectionPage("suites", "Run Suites", "suites.html", "Run",
                    "Run database validation and API-to-database integration suites.",
                    "runs"),
        SectionPage("runs", "Run History", "runs.html", "Run",
                    "Every database suite run with logs and reports."),
        SectionPage("environments", "Connections", "environments.html", "Configure",
                    "Database target per environment; credentials come from .env."),
    ],
    "mobile": [
        SectionPage("dashboard", "Overview", "mobile.html", "Overview",
                    "Planned Appium integration and what is needed to enable it."),
    ],
}  # fmt: skip
KIND_MODULE = {"record": "ui", "playback": "ui", "debug": "ui", "ui": "ui", "api": "api",
               "database": "database", "mobile": "mobile"}  # fmt: skip
RUN_KIND_LABELS = {"record": "Recording", "playback": "Playback", "debug": "Debug", "ui": "Suite",
                   "api": "API", "database": "Database", "mobile": "Mobile"}  # fmt: skip


def section_context(module: str, page: str) -> dict[str, Any]:
    """Navigation grouped by stage plus the current page's purpose and suggested next step."""
    pages = MODULE_PAGES[module]
    by_key = {p.key: p for p in pages}
    current = by_key[page]
    return {
        "module": module,
        "module_title": MODULES[module]["title"],
        "page": page,
        "page_info": current,
        "next_page": by_key.get(current.next) if current.next else None,
        "nav_groups": [
            (stage, [p for p in pages if p.stage == stage])
            for stage in STAGES
            if any(p.stage == stage for p in pages)
        ],  # fmt: skip
    }


def create_app(runs: RunManager | None = None) -> Flask:
    app = Flask(__name__)
    runs = runs or RunManager()
    app.register_blueprint(create_studio_blueprint(runs))
    app.register_blueprint(create_api_studio_blueprint(runs))

    @app.template_filter("run_duration")
    def run_duration(meta: RunMeta) -> str:
        start, end = stats.parse_time(meta.started_at), stats.parse_time(meta.finished_at)
        if not start or not end:
            return "running" if meta.status == "running" else "—"
        seconds = (end - start).total_seconds()
        return (
            f"{seconds:.0f} s"
            if seconds < 90
            else f"{int(seconds // 60)}m {int(seconds % 60):02d}s"
        )

    @app.before_request
    def same_origin_posts_only() -> None:
        # CSRF guard: state-changing requests must come from this portal's own pages.
        if request.method != "POST":
            return
        source = request.headers.get("Origin") or request.headers.get("Referer")
        if not source or urlparse(source).netloc != request.host:
            abort(403, "Cross-origin request blocked")

    def project_or_404(name: str) -> Project:
        try:
            return get_project(name)
        except ConfigurationError:
            abort(404, f"Unknown project '{name}'")

    def module_page(project: Project, module: str, page: str = "dashboard", **context: Any) -> str:
        spec = MODULES[module]
        pages = {p.key: p for p in MODULE_PAGES[module]}
        if page not in pages:
            abort(404)
        files = {layer: project.test_files(layer) for layer in spec["layers"]}
        extra: dict[str, Any] = {}
        if page == "dashboard":
            builder = {"ui": stats.ui_stats, "api": stats.api_stats,
                       "database": stats.database_stats}.get(module)  # fmt: skip
            extra["stats"] = builder(runs, project) if builder else {}
        elif page == "environments":
            extra["environments"] = stats.environments(project)
        elif page == "schemas":
            extra["schemas"] = stats.schema_summaries(project)
        elif page == "healing":
            extra["heals"] = stats.heal_log(runs, project)
        elif page == "visual":
            extra["baselines"] = VisualStore(project).listing()["baselines"]
        kinds = spec["kinds"]
        return render_template(
            pages[page].template,
            project=project,
            projects=list_projects(),
            **section_context(module, page),
            files=files,
            runs=runs.history(project, kinds, limit=200 if page == "runs" else 15),
            run_kind_labels=RUN_KIND_LABELS,
            browsers=SUPPORTED_BROWSERS,
            slow_mo_choices=SLOW_MO_CHOICES,
            **extra,
            **context,
        )

    # ------------------------------------------------------------------ home / projects
    @app.get("/")
    def home() -> str | Response:
        projects = list_projects()
        selected = request.args.get("project") or (projects[0].name if projects else None)
        project = project_or_404(selected) if selected else None
        summary = stats.home_stats(runs, project) if project else None
        return render_template(
            "home.html", projects=projects, project=project, modules=MODULES, stats=summary,
            module_pages=MODULE_PAGES,
        )  # fmt: skip

    @app.route("/projects/new", methods=["GET", "POST"])
    def new_project() -> str | Response | tuple[str, int]:
        if request.method == "GET":
            return render_template("project_new.html", projects=list_projects(), form={})
        form = request.form
        try:
            project = create_project(
                form.get("name", "").strip(),
                form.get("ui_base_url", ""),
                form.get("api_base_url", ""),
            )
        except ConfigurationError as exc:
            return (
                render_template(
                    "project_new.html", projects=list_projects(), form=form, error=str(exc)
                ),
                400,
            )
        return redirect(url_for("home", project=project.name))

    @app.get("/p/<name>/<module>")
    def module(name: str, module: str) -> str:
        if module not in MODULES:
            abort(404)
        return module_page(project_or_404(name), module)

    @app.get("/p/<name>/<module>/<page>")
    def module_view(name: str, module: str, page: str) -> str:
        if module not in MODULES:
            abort(404)
        return module_page(project_or_404(name), module, page)

    # ------------------------------------------------------------------ UI: record & play
    @app.post("/p/<name>/ui/record")
    def record(name: str) -> Response | tuple[str, int]:
        project = project_or_404(name)
        try:
            meta = runs.start_recording(
                project,
                request.form.get("recording_name", "").strip().lower(),
                request.form.get("url", "").strip() or project.ui_base_url,
                request.form.get("browser", "chromium"),
            )
        except ValueError as exc:
            return module_page(project, "ui", "suites", error=str(exc)), 400
        return redirect(url_for("run_page", name=name, run_id=meta.run_id))

    @app.get("/p/<name>/recordings/<filename>")
    def recording_source(name: str, filename: str) -> str:
        project = project_or_404(name)
        if filename not in project.recordings():
            abort(404)
        source = (project.recordings_dir / filename).read_text(encoding="utf-8")
        return render_template(
            "recording.html", project=project, projects=list_projects(),
            filename=filename, source=source,
        )  # fmt: skip

    @app.post("/p/<name>/recordings/<filename>/delete")
    def delete_recording(name: str, filename: str) -> Response:
        project = project_or_404(name)
        if filename not in project.recordings():
            abort(404)
        (project.recordings_dir / filename).unlink()
        return redirect(url_for("module_view", name=name, module="ui", page="suites"))

    # ------------------------------------------------------------------ test runs
    @app.post("/p/<name>/<module>/run")
    def run_tests(name: str, module: str) -> Response | tuple[str, int]:
        if module not in MODULES or module == "mobile":
            abort(404)
        project = project_or_404(name)
        target = request.form.get("target", "")

        # Only targets the portal itself listed are accepted (no free-form PyTest arguments).
        allowed = {f"tests/{layer}": f"All {layer} tests" for layer in MODULES[module]["layers"]}
        for layer in MODULES[module]["layers"]:
            allowed.update({path: path for path in project.test_files(layer)})
        if module == "ui":
            allowed["recordings"] = "All recordings"
            allowed.update({f"recordings/{f}": f"recordings/{f}" for f in project.recordings()})
        if target not in allowed:
            return module_page(project, module, "suites", error=f"Unknown target '{target}'"), 400

        is_ui = module == "ui"
        try:
            meta = runs.start_tests(
                project,
                kind=module,
                title=allowed[target],
                targets=[target],
                environment=request.form.get("environment", "qa"),
                browser=request.form.get("browser") if is_ui else None,
                headed=is_ui and request.form.get("headed") == "on",
                slow_mo_ms=int(request.form.get("slow_mo_ms", "0") or 0) if is_ui else 0,
            )
        except ValueError as exc:
            return module_page(project, module, "suites", error=str(exc)), 400
        return redirect(url_for("run_page", name=name, run_id=meta.run_id))

    def run_or_404(project: Project, run_id: str) -> RunMeta:
        try:
            meta = runs.get(project, run_id)
        except ValueError:
            abort(404)
        if meta is None:
            abort(404)
        return meta

    @app.get("/p/<name>/runs/<run_id>")
    def run_page(name: str, run_id: str) -> str:
        project = project_or_404(name)
        meta = run_or_404(project, run_id)
        back = KIND_MODULE.get(meta.kind, "ui")
        return render_template(
            "run.html", project=project, projects=list_projects(), run=meta, back=back,
            **section_context(back, "runs" if back != "mobile" else "dashboard"),
        )  # fmt: skip

    @app.get("/p/<name>/runs/<run_id>/status")
    def run_status(name: str, run_id: str) -> Response:
        project = project_or_404(name)
        meta = run_or_404(project, run_id)
        offset = max(int(request.args.get("offset", "0") or 0), 0)
        text, new_offset = runs.read_log(project, run_id, offset)
        return jsonify(
            status=meta.status, exit_code=meta.exit_code, has_report=meta.has_report,
            log=text, offset=new_offset,
        )  # fmt: skip

    @app.post("/p/<name>/runs/<run_id>/stop")
    def stop_run(name: str, run_id: str) -> Response:
        project = project_or_404(name)
        run_or_404(project, run_id)
        runs.stop(run_id)
        return redirect(url_for("run_page", name=name, run_id=run_id))

    @app.get("/p/<name>/runs/<run_id>/report")
    def run_report(name: str, run_id: str) -> Response:
        project = project_or_404(name)
        run_or_404(project, run_id)
        report = runs.run_dir(project, run_id) / "report.html"
        if not report.is_file():
            abort(404)
        return send_file(report)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Unified QA portal")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    # Localhost only: the portal can launch browsers and run code on this machine.
    create_app().run(host="127.0.0.1", port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
