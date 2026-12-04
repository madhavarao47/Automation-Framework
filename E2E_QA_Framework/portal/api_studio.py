"""JSON API behind the API Studio (collections of requests, assertions and generated suites)."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values
from flask import Blueprint, Response, abort, jsonify, request, send_file

from portal.runner import RunManager, RunMeta
from portal.studio import read_jsonl
from qa_framework.api.codegen import PYTEST_DIR, generate_pytest, generate_rest_assured
from qa_framework.api.collection import (
    ASSERTION_TYPES,
    AUTH_TYPES,
    COLLECTIONS_DIR,
    JSON_TYPES,
    METHODS,
    SCHEMAS_DIR,
    ApiCollection,
    infer_schema,
    load_collection,
    save_collection,
    validate_name,
    validate_schema_name,
)
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.projects import Project, get_project

SEND_TIMEOUT_SECONDS = 180


def _environment_urls(project: Project) -> dict[str, str]:
    """API base URL per environment (raw YAML: the portal never loads project secrets)."""
    urls = {}
    for env in project.environments:
        path = project.path / "config" / "environments" / f"{env}.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        urls[env] = str((data.get("api") or {}).get("base_url") or project.api_base_url)
    return urls


def create_api_studio_blueprint(runs: RunManager) -> Blueprint:
    bp = Blueprint("api_studio", __name__, url_prefix="/api/p/<name>/api")

    def project_of(name: str) -> Project:
        try:
            return get_project(name)
        except ConfigurationError:
            abort(404)

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def collection_path(project: Project, name: str) -> Path:
        return project.path / COLLECTIONS_DIR / f"{validate_name(name)}.json"

    def load(project: Project, name: str) -> ApiCollection:
        path = collection_path(project, name)
        if not path.is_file():
            abort(404)
        return load_collection(path)

    def environment(project: Project, data: dict[str, Any]) -> str:
        env = str(data.get("environment") or "qa")
        if env not in project.environments:
            raise ValueError(f"Unknown environment '{env}'")
        return env

    def run_of(project: Project, run_id: str) -> RunMeta:
        try:
            meta = runs.get(project, run_id)
        except ValueError:
            abort(404)
        if meta is None or meta.kind != "api":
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
        folder = project.path / COLLECTIONS_DIR
        collections = []
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                c = load_collection(path)
            except ConfigurationError as exc:
                collections.append({"name": path.stem, "error": str(exc)})
                continue
            collections.append({
                "name": c.name, "requests": len(c.requests), "updated_at": c.updated_at,
                "has_test": (project.path / PYTEST_DIR / f"test_{c.name}.py").is_file(),
            })  # fmt: skip
        schemas = sorted(p.stem for p in (project.path / SCHEMAS_DIR).glob("*.json"))
        env_file = project.path / ".env"
        # Names only: values never leave the project's .env.
        defined = (
            sorted(k for k, v in dotenv_values(env_file).items() if v) if env_file.is_file() else []
        )
        history = runs.history(project, ("api",), limit=15)
        return jsonify(
            collections=collections,
            schemas=schemas,
            env_vars=defined,
            environments=project.environments,
            base_urls=_environment_urls(project),
            runs=[m.__dict__ for m in history if m.extra.get("collection")],
            methods=METHODS, auth_types=AUTH_TYPES, json_types=JSON_TYPES,
            assertion_types=ASSERTION_TYPES,
        )  # fmt: skip

    # ------------------------------------------------------------------ collections
    @bp.get("/collections/<collection>")
    def get_collection(name: str, collection: str) -> Response:
        return jsonify(collection=load(project_of(name), collection).to_dict())

    @bp.post("/collections/<collection>/save")
    def save(name: str, collection: str) -> Response:
        project = project_of(name)
        data = body().get("collection")
        parsed = ApiCollection.from_dict({**(data or {}), "name": validate_name(collection)})
        path = collection_path(project, collection)
        if body().get("create") and path.exists():
            raise ValueError(f"Collection '{collection}' already exists")
        save_collection(path, parsed)
        return jsonify(collection=parsed.to_dict())

    @bp.post("/collections/<collection>/delete")
    def delete(name: str, collection: str) -> Response:
        project = project_of(name)
        path = collection_path(project, collection)
        if not path.is_file():
            abort(404)
        path.unlink()
        return jsonify(deleted=collection)

    @bp.post("/import")
    def import_collection(name: str) -> Response:
        project = project_of(name)
        parsed = ApiCollection.from_dict(body().get("collection"))
        path = collection_path(project, parsed.name)
        if path.exists() and not body().get("overwrite"):
            raise ValueError(f"Collection '{parsed.name}' already exists")
        save_collection(path, parsed)
        return jsonify(collection=parsed.to_dict())

    # ------------------------------------------------------------------ execution
    @bp.post("/send")
    def send(name: str) -> Response:
        """Run requests 1..upto of an unsaved collection and return their results."""
        project = project_of(name)
        data = body()
        parsed = ApiCollection.from_dict(data.get("collection"))
        upto = int(data.get("upto") or len(parsed.requests))
        if not 1 <= upto <= len(parsed.requests):
            raise ValueError("Nothing to send")
        env = environment(project, data)
        scratch = project.path / "reports" / "api_send" / uuid.uuid4().hex
        scratch.mkdir(parents=True)
        try:
            (scratch / "collection.json").write_text(json.dumps(parsed.to_dict()), "utf-8")
            command = [
                sys.executable, "-m", "qa_framework.api.runner",
                "--collection", str(scratch / "collection.json"),
                "--out", str(scratch), "--env", env, "--upto", str(upto), "--no-report",
            ]  # fmt: skip
            try:
                done = runs.run_sync(project, command, SEND_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("The request did not finish in time") from exc
            events = read_jsonl(scratch / "events.jsonl")
            if not events:
                tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
                raise ValueError("Request failed to run: " + " ".join(tail))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        return jsonify(events=events)

    @bp.post("/collections/<collection>/run")
    def run(name: str, collection: str) -> Response:
        project = project_of(name)
        meta = runs.start_api_collection(
            project, validate_name(collection), environment(project, body())
        )
        return jsonify(run=meta.__dict__)

    @bp.get("/runs/<run_id>")
    def run_state(name: str, run_id: str) -> Response:
        project = project_of(name)
        meta = run_of(project, run_id)
        events = read_jsonl(runs.run_dir(project, run_id) / "events.jsonl")
        return jsonify(run=meta.__dict__, events=events)

    # ------------------------------------------------------------------ code generation
    @bp.get("/collections/<collection>/code")
    def code(name: str, collection: str) -> Response:
        project = project_of(name)
        parsed = load(project, collection)
        if request.args.get("target") == "java":
            files = generate_rest_assured(parsed, project.api_base_url, _environment_urls(project))
        else:
            files = [generate_pytest(parsed)]
        return jsonify(files=[f.__dict__ for f in files])

    @bp.post("/collections/<collection>/generate")
    def generate(name: str, collection: str) -> Response:
        project = project_of(name)
        generated = generate_pytest(load(project, collection))
        target = project.path / generated.path
        target.parent.mkdir(parents=True, exist_ok=True)
        init = target.parent / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
        target.write_text(generated.content, encoding="utf-8")
        return jsonify(path=generated.path)

    @bp.get("/collections/<collection>/rest-assured.zip")
    def rest_assured_zip(name: str, collection: str) -> Response:
        project = project_of(name)
        parsed = load(project, collection)
        buffer = io.BytesIO()
        root = f"{parsed.name}-rest-assured"
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for f in generate_rest_assured(
                parsed, project.api_base_url, _environment_urls(project)
            ):
                archive.writestr(f"{root}/{f.path}", f.content)
        buffer.seek(0)
        return send_file(buffer, mimetype="application/zip", as_attachment=True,
                         download_name=f"{root}.zip")  # fmt: skip

    # ------------------------------------------------------------------ schemas
    @bp.get("/schemas/<schema>")
    def get_schema(name: str, schema: str) -> Response:
        project = project_of(name)
        path = project.path / SCHEMAS_DIR / f"{validate_schema_name(schema)}.json"
        if not path.is_file():
            abort(404)
        return jsonify(name=schema, schema=json.loads(path.read_text(encoding="utf-8")))

    @bp.post("/schemas")
    def save_schema(name: str) -> Response:
        project = project_of(name)
        data = body()
        schema_name = validate_schema_name(str(data.get("name") or ""))
        if "sample" not in data:
            raise ValueError("A sample response body is required")
        path = project.path / SCHEMAS_DIR / f"{schema_name}.json"
        if path.exists() and not data.get("overwrite"):
            raise ValueError(f"Schema '{schema_name}' already exists")
        schema = infer_schema(data["sample"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
        return jsonify(name=schema_name, schema=schema)

    return bp
