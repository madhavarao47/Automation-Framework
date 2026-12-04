"""API Studio: collection model, runner (real HTTP on a local server), codegen and portal API."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from flask.testing import FlaskClient

from portal import app as portal_app
from portal.runner import RunManager
from qa_framework import projects
from qa_framework.api.codegen import generate_pytest, generate_rest_assured
from qa_framework.api.collection import (
    ApiCollection,
    ApiRequest,
    MissingValueError,
    PathNotFoundError,
    infer_schema,
    json_path,
    resolve,
    save_collection,
)
from qa_framework.api.runner import JsonlWriter, execute
from qa_framework.core.api_client import APIClient
from qa_framework.core.config_manager import get_settings
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import PROJECT_DIR_ENV
from qa_framework.projects import Project, create_project

PASSWORD = "s3cret-pass"
TOKEN = "tok-abc-123"
SAME_ORIGIN = {"Origin": "http://localhost"}


class _Api(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass

    def _send(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/auth/login":
            if payload.get("password") == PASSWORD:
                self._send(200, {"id": 7, "username": payload["username"], "accessToken": TOKEN},
                           {"X-Request-Id": "req-1"})  # fmt: skip
            else:
                self._send(401, {"message": "Invalid credentials"})
        elif self.path == "/items":
            self._send(201, {"id": 99, **payload})
        else:
            self._send(404, {"message": "not found"})

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        url = urlsplit(self.path)
        if url.path == "/auth/me":
            if self.headers.get("Authorization") == f"Bearer {TOKEN}":
                self._send(200, {"id": 7, "name": "Ada", "active": True})
            else:
                self._send(401, {"message": "unauthorized"})
        elif url.path == "/items":
            limit = int(parse_qs(url.query).get("limit", ["3"])[0])
            self._send(200, {"items": [{"id": i, "price": i * 1.5} for i in range(1, limit + 1)]})
        elif url.path.startswith("/items/"):
            self._send(200, {"id": int(url.path.rsplit("/", 1)[1]), "price": 1.5})
        else:
            self._send(404, {"message": "not found"})


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Api)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
def project(server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Project]:
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path)
    created = create_project("shop", "https://shop.test", server, tmp_path)
    (created.path / ".env").write_text(f"API_USERNAME=ada\nAPI_PASSWORD={PASSWORD}\n")
    monkeypatch.setenv(PROJECT_DIR_ENV, str(created.path))
    # Loading settings copies the project's .env into os.environ; restore it afterwards.
    for name in ("API_USERNAME", "API_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield created
    get_settings.cache_clear()


def flow(**overrides: Any) -> dict[str, Any]:
    data = {
        "name": "shop_flow",
        "variables": {"limit": 2},
        "requests": [
            {"name": "Login", "method": "POST", "path": "/auth/login",
             "body": {"username": "${API_USERNAME}", "password": "${API_PASSWORD}"},
             "assertions": [{"type": "status", "value": [200]},
                            {"type": "header", "path": "Content-Type", "value": "json"}],
             "extract": [{"var": "token", "path": "accessToken"}, {"var": "user_id", "path": "id"},
                         {"var": "request_id", "source": "header", "path": "X-Request-Id"}]},
            {"name": "Me", "path": "/auth/me", "auth": {"type": "bearer", "token": "{{token}}"},
             "assertions": [{"type": "status", "value": "200"},
                            {"type": "json_equals", "path": "id", "value": "{{user_id}}"},
                            {"type": "json_equals", "path": "active", "value": True},
                            {"type": "schema", "value": "me"}]},
            {"name": "List", "path": "/items", "params": {"limit": "{{limit}}"},
             "assertions": [{"type": "json_length", "path": "items", "value": 2},
                            {"type": "json_type", "path": "items[0].price", "value": "number"},
                            {"type": "response_time", "value": 5000}],
             "extract": [{"var": "item_id", "path": "items[1].id"}]},
            {"name": "Get", "path": "/items/{{item_id}}",
             "assertions": [{"type": "json_equals", "path": "id", "value": "{{item_id}}"}]},
            {"name": "Create", "method": "POST", "path": "/items", "body": {"owner": "{{user_id}}"},
             "assertions": [{"type": "status", "value": [200, 201]},
                            {"type": "json_equals", "path": "owner", "value": 7},
                            {"type": "body_contains", "value": "owner"}]},
        ],
    }  # fmt: skip
    data.update(overrides)
    return data


def _write_schema(project: Project) -> None:
    folder = project.path / "api" / "schemas"
    folder.mkdir(parents=True, exist_ok=True)
    schema = infer_schema({"id": 7, "name": "Ada", "active": True})
    (folder / "me.json").write_text(json.dumps(schema))


# --------------------------------------------------------------------------- model
@pytest.mark.parametrize(
    "request_data",
    [
        {"path": "/x", "body": {"password": "hunter2"}},
        {"path": "/x", "headers": {"Authorization": "Bearer abc"}},
        {"path": "/x", "auth": {"type": "bearer", "token": "abc"}},
        {"path": "/x", "auth": {"type": "basic", "username": "u", "password": "p"}},
        {"path": "/x", "params": {"api_key": "123"}},
        {"path": "ftp://host/x"},
        {"path": "/x", "method": "TRACE"},
        {"path": "/x", "assertions": [{"type": "status", "value": "abc"}]},
        {"path": "/x", "assertions": [{"type": "json_equals", "value": 1}]},
    ],
)
def test_invalid_or_secret_literals_are_rejected(request_data: dict) -> None:
    with pytest.raises(ConfigurationError):
        ApiRequest.from_dict({"name": "r", **request_data})


def test_secret_references_are_accepted() -> None:
    r = ApiRequest.from_dict({
        "name": "r", "path": "/x", "body": {"password": "${API_PASSWORD}"},
        "headers": {"Authorization": "{{auth_header}}"},
        "auth": {"type": "basic", "username": "ada", "password": "${API_PASSWORD}"},
    })  # fmt: skip
    assert r.auth.password == "${API_PASSWORD}"


def test_resolve_keeps_types_and_reports_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_TEST_SECRET", "xyz")
    values = {"id": 5, "name": "Ada"}
    template = {"id": "{{id}}", "p": "/u/{{id}}/{{name}}", "s": "${QA_TEST_SECRET}"}
    assert resolve(template, values) == {"id": 5, "p": "/u/5/Ada", "s": "xyz"}
    with pytest.raises(MissingValueError, match="nope"):
        resolve("{{nope}}", values)
    monkeypatch.delenv("QA_TEST_SECRET")
    with pytest.raises(MissingValueError, match="QA_TEST_SECRET"):
        resolve("${QA_TEST_SECRET}", values)


def test_json_path() -> None:
    doc = {"a": {"b": [{"c": 1}, {"c": 2}]}, "full-name": "x", "list": [[1, 2]]}
    assert json_path(doc, "a.b[1].c") == 2
    assert json_path(doc, "$.a.b[0].c") == 1
    assert json_path(doc, '["full-name"]') == "x"
    assert json_path(doc, "list[0][1]") == 2
    assert json_path(doc, "") == doc
    with pytest.raises(PathNotFoundError):
        json_path(doc, "a.b[5]")
    with pytest.raises(ConfigurationError):
        json_path(doc, "a..b")


def test_infer_schema_describes_shape() -> None:
    schema = infer_schema({"id": 1, "tags": ["x"], "price": 1.5, "owner": None})
    assert schema["type"] == "object"
    assert schema["required"] == ["id", "owner", "price", "tags"]
    assert schema["properties"]["tags"] == {"type": "array", "items": {"type": "string"}}
    assert schema["properties"]["price"] == {"type": "number"}


# --------------------------------------------------------------------------- runner
def _execute(project: Project, data: dict, tmp_path: Path) -> tuple[dict, str]:
    collection = ApiCollection.from_dict(data)
    client = APIClient(get_settings("qa").api)
    try:
        result = execute(collection, client, JsonlWriter(tmp_path / "events.jsonl"))
    finally:
        client.close()
    return result, (tmp_path / "events.jsonl").read_text()


def test_execute_chains_values_and_masks_secrets(project: Project, tmp_path: Path) -> None:
    _write_schema(project)
    result, raw = _execute(project, flow(), tmp_path)

    by_step = {e["step"]: e for e in result["events"]}
    assert result["summary"]["status"] == "passed", [e.get("assertions") for e in result["events"]]
    assert result["summary"]["passed"] == 5
    assert by_step[1]["extracted"] == {"token": "***", "user_id": 7, "request_id": "req-1"}
    assert by_step[3]["url"].endswith("/items?limit=2")
    assert by_step[5]["request"]["body"] == {"owner": 7}
    assert PASSWORD not in raw
    assert TOKEN not in raw


def test_execute_reports_failures_clearly(project: Project, tmp_path: Path) -> None:
    data = flow()
    data["requests"][0]["body"]["password"] = "${WRONG_PASSWORD_VAR}"
    data["requests"][2]["assertions"] = [
        {"type": "json_length", "path": "items", "value": 9},
        {"type": "json_exists", "path": "missing.field"},
        {"type": "schema", "value": "nope"},
    ]
    result, _ = _execute(project, data, tmp_path)
    by_step = {e["step"]: e for e in result["events"]}

    # Step 4 only needs item_id, which step 3 still extracted despite its failed checks.
    assert result["summary"]["failed"] == 4
    assert by_step[4]["passed"] is True
    assert "WRONG_PASSWORD_VAR" in by_step[1]["error"]
    assert "token" in by_step[2]["error"]  # never extracted, so the chain explains itself
    messages = [a["message"] for a in by_step[3]["assertions"]]
    assert messages[0] == "length 2"
    assert "not found" in messages[1]
    assert "Schema 'nope' not found" in messages[2]


# --------------------------------------------------------------------------- code generation
def test_generated_pytest_runs_green_against_the_api(project: Project) -> None:
    _write_schema(project)
    collection = ApiCollection.from_dict(flow())
    generated = generate_pytest(collection)
    compile(generated.content, generated.path, "exec")
    target = project.path / generated.path
    target.parent.mkdir(parents=True, exist_ok=True)
    (target.parent / "__init__.py").write_text("")
    target.write_text(generated.content)
    assert generated.path in project.test_files("api")

    env = {**os.environ, PROJECT_DIR_ENV: str(project.path)}
    env.pop("API_PASSWORD", None)  # must come from the project's .env
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", generated.path, "-q", "-p", "no:cacheprovider",
         "-p", "no:randomly"],
        cwd=project.path, env=env, capture_output=True, text=True, timeout=180, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout[-3000:]
    assert "1 passed" in done.stdout


def test_rest_assured_project_matches_reference_layout(project: Project) -> None:
    _write_schema(project)
    files = {
        f.path: f.content
        for f in generate_rest_assured(
            ApiCollection.from_dict(flow()), "https://api.test", {"qa": "https://qa.api.test"}
        )  # fmt: skip
    }
    for path in ("pom.xml", "testng.xml", "README.md",
                 "src/test/java/com/apitest/base/BaseTest.java",
                 "src/test/java/com/apitest/config/ConfigReader.java",
                 "src/test/java/com/apitest/tests/ShopFlowTest.java",
                 "src/test/resources/config.properties",
                 "src/test/resources/config-qa.properties",
                 "src/test/resources/schemas/me.json"):  # fmt: skip
        assert path in files, path
    test = files["src/test/java/com/apitest/tests/ShopFlowTest.java"]
    assert '@Test(priority = 1, description = "Login")' in test
    assert 'dependsOnMethods = {"step01Login"}' in test
    assert 'dependsOnMethods = {"step01Login", "step03List"}' not in test  # step 4 needs only 3
    assert 'dependsOnMethods = {"step03List"}' in test
    assert '.header("Authorization", "Bearer " + resolve("{{token}}"))' in test
    assert '.body("id", equalTo(var("user_id")))' in test
    assert ".statusCode(anyOf(is(200), is(201)))" in test
    assert '.body("items.size()", equalTo(2))' in test
    assert 'matchesJsonSchemaInClasspath("schemas/me.json")' in test
    assert 'VARS.put("token", response.path("accessToken"));' in test
    assert 'VARS.put("request_id", response.header("X-Request-Id"));' in test
    assert "json-schema-validator" in files["pom.xml"]
    assert "com.apitest.tests.ShopFlowTest" in files["testng.xml"]
    assert 'System.getProperty("baseUrl", ConfigReader.get("baseUrl"))' in files[
        "src/test/java/com/apitest/base/BaseTest.java"]  # fmt: skip
    assert "export API_PASSWORD=..." in files["README.md"]
    assert PASSWORD not in json.dumps(files)


# --------------------------------------------------------------------------- portal
@pytest.fixture
def client(project: Project) -> FlaskClient:
    return portal_app.create_app(RunManager()).test_client()


def post(client: FlaskClient, path: str, body: dict | None = None):
    return client.post(path, data=json.dumps(body or {}), content_type="application/json",
                       headers=SAME_ORIGIN)  # fmt: skip


def test_api_page_renders_studio(client: FlaskClient) -> None:
    html = client.get("/p/shop/api/studio").get_data(as_text=True)
    labels = ("API Automation Helper", "Run Collection", "Generate PyTest", "REST Assured (Java)",
              "Download Maven Project", "Send", "Extract variables")  # fmt: skip
    for label in labels:
        assert label in html


def test_portal_collection_lifecycle(client: FlaskClient, project: Project) -> None:
    base = "/api/p/shop/api"
    assert post(client, f"{base}/collections/shop_flow/save",
                {"collection": flow(), "create": True}).status_code == 200  # fmt: skip
    again = post(
        client, f"{base}/collections/shop_flow/save", {"collection": flow(), "create": True}
    )
    assert again.status_code == 400

    state = client.get(f"{base}/state").get_json()
    assert [c["name"] for c in state["collections"]] == ["shop_flow"]
    assert state["env_vars"] == ["API_PASSWORD", "API_USERNAME"]
    assert PASSWORD not in json.dumps(state)

    sent = post(client, f"{base}/send", {"collection": flow(), "upto": 3, "environment": "qa"})
    events = sent.get_json()["events"]
    assert [e["step"] for e in events if e["event"] == "request"] == [1, 2, 3]
    assert events[2]["passed"] is True
    assert not (project.path / "reports" / "api_send").exists() or not any(
        (project.path / "reports" / "api_send").iterdir())  # fmt: skip

    schema = post(
        client,
        f"{base}/schemas",
        {"name": "me", "sample": {"id": 7, "name": "Ada", "active": True}},
    )
    assert schema.status_code == 200
    assert post(client, f"{base}/schemas", {"name": "me", "sample": {}}).status_code == 400

    code = client.get(f"{base}/collections/shop_flow/code?target=pytest").get_json()
    assert code["files"][0]["path"] == "tests/api/generated/test_shop_flow.py"
    written = post(client, f"{base}/collections/shop_flow/generate").get_json()
    assert (project.path / written["path"]).is_file()

    archive = zipfile.ZipFile(
        io.BytesIO(client.get(f"{base}/collections/shop_flow/rest-assured.zip").data)
    )
    assert (
        "shop_flow-rest-assured/src/test/java/com/apitest/tests/ShopFlowTest.java"
        in archive.namelist()
    )

    assert post(client, f"{base}/collections/shop_flow/delete").status_code == 200
    assert client.get(f"{base}/collections/shop_flow").status_code == 404


def test_portal_rejects_bad_input(client: FlaskClient) -> None:
    base = "/api/p/shop/api"
    bad = flow()
    bad["requests"][0]["body"]["password"] = "literal"
    assert (
        post(client, f"{base}/collections/shop_flow/save", {"collection": bad}).status_code == 400
    )
    assert (
        post(client, f"{base}/collections/Bad-Name/save", {"collection": flow()}).status_code == 400
    )
    assert post(client, f"{base}/schemas", {"name": "../x", "sample": {}}).status_code == 400
    assert (
        post(client, f"{base}/send", {"collection": flow(), "environment": "prod"}).status_code
        == 400
    )
    cross = client.post(f"{base}/collections/shop_flow/save", json={"collection": flow()},
                        headers={"Origin": "https://evil.test"})  # fmt: skip
    assert cross.status_code == 403


def test_portal_runs_collection_in_background(client: FlaskClient, project: Project) -> None:
    _write_schema(project)
    save_collection(
        project.path / "api_collections" / "shop_flow.json", ApiCollection.from_dict(flow())
    )
    run = post(
        client, "/api/p/shop/api/collections/shop_flow/run", {"environment": "qa"}
    ).get_json()["run"]
    deadline = time.monotonic() + 120
    while True:
        data = client.get(f"/api/p/shop/api/runs/{run['run_id']}").get_json()
        if data["run"]["status"] != "running" or time.monotonic() > deadline:
            break
        time.sleep(0.3)
    assert data["run"]["status"] == "passed", data
    assert data["run"]["has_report"] is True
    assert next(e for e in data["events"] if e["event"] == "summary")["passed"] == 5
