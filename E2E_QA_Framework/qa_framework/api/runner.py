"""Runs an API collection: sends each request, checks assertions, chains extracted variables.

Usage (from a project directory)::

    python -m qa_framework.api.runner --collection api_collections/users.json --out reports/runs/x

Writes ``events.jsonl`` (one ``request`` event per step and a ``summary``) and ``report.html``.
Exit code 0 when every enabled request passed.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from qa_framework.api.collection import (
    ApiCollection,
    ApiRequest,
    Assertion,
    MissingValueError,
    PathNotFoundError,
    auth_for,
    json_path,
    json_type,
    load_collection,
    load_schema,
    resolve,
)
from qa_framework.core.api_client import APIClient, APIResponse
from qa_framework.core.exceptions import APIClientError, ConfigurationError
from qa_framework.core.logger import MASK, mask_mapping, mask_sensitive
from qa_framework.utilities.assertions import assert_json_schema

_MASKED_HEADERS = {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key"}
_SENSITIVE_QUERY = ("token", "key", "secret", "password", "auth", "signature", "sig")
_MAX_BODY = 50_000
_NO_JSON = object()


def _now_ms() -> float:
    return time.monotonic() * 1000


class JsonlWriter:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path

    def write(self, record: dict[str, Any]) -> None:
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=str) + "\n")


def _mask_headers(headers: Any) -> dict[str, str]:
    return {
        k: MASK if k.lower() in _MASKED_HEADERS else mask_sensitive(str(v))
        for k, v in dict(headers).items()
    }


def _mask_url(url: str) -> str:
    parts = urlsplit(url)
    query = [
        (k, MASK if any(s in k.lower() for s in _SENSITIVE_QUERY) else v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


@dataclass
class Prepared:
    method: str
    path: str
    params: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None
    basic: tuple[str, str] | None = None


def prepare(request: ApiRequest, collection: ApiCollection, variables: dict[str, Any]) -> Prepared:
    """Resolve placeholders and apply auth; raises MissingValueError for unset values."""
    prepared = Prepared(
        method=request.method,
        path=str(resolve(request.path, variables)),
        params={k: resolve(v, variables) for k, v in request.params.items()},
        headers={k: str(resolve(v, variables)) for k, v in request.headers.items()},
        body=resolve(request.body, variables),
    )
    auth = auth_for(request, collection.auth)
    if auth.type == "bearer":
        prepared.headers["Authorization"] = f"Bearer {resolve(auth.token, variables)}"
    elif auth.type == "basic":
        prepared.basic = (
            str(resolve(auth.username, variables)),
            str(resolve(auth.password, variables)),
        )
    elif auth.type == "api_key":
        prepared.headers[auth.header] = str(resolve(auth.value, variables))
    return prepared


def send(client: APIClient, prepared: Prepared) -> APIResponse:
    kwargs: dict[str, Any] = {"params": prepared.params or None, "headers": prepared.headers}
    if prepared.body is not None:
        kwargs["json"] = prepared.body
    if prepared.basic:
        kwargs["auth"] = prepared.basic
    return client.request(prepared.method, prepared.path, **kwargs)


def check(
    assertion: Assertion, response: APIResponse, body: Any, variables: dict[str, Any]
) -> tuple[bool, str]:
    """Evaluate one assertion; returns (passed, message)."""
    t = assertion.type
    if t == "status":
        ok = response.status_code in assertion.value
        return ok, f"status {response.status_code}" + (
            "" if ok else f", expected {assertion.value}"
        )
    if t == "response_time":
        ok = response.elapsed_ms <= assertion.value
        return ok, f"{response.elapsed_ms:.0f} ms (limit {assertion.value} ms)"
    if t == "header":
        actual = response.headers.get(assertion.path)
        if actual is None:
            return False, f"header '{assertion.path}' missing"
        expected = str(resolve(assertion.value, variables))
        ok = expected.lower() in actual.lower()
        shown = MASK if assertion.path.lower() in _MASKED_HEADERS else actual
        return ok, f"{assertion.path}: {shown}"
    if t == "body_contains":
        expected = str(resolve(assertion.value, variables))
        ok = expected in response.text
        return ok, "found" if ok else f"'{expected[:80]}' not in body"
    if body is _NO_JSON:
        return False, "response body is not JSON"
    if t == "schema":
        try:
            assert_json_schema(body, load_schema(assertion.value))
        except AssertionError as exc:
            return False, str(exc)[:1500]
        return True, f"valid against {assertion.value}.json"
    try:
        actual = json_path(body, assertion.path)
    except PathNotFoundError:
        return False, f"path '{assertion.path}' not found"
    if t == "json_exists":
        return True, f"{assertion.path} = {json.dumps(mask_mapping(actual))[:120]}"
    if t == "json_type":
        kind = json_type(actual)
        ok = kind == assertion.value or (assertion.value == "number" and kind == "integer")
        return ok, f"type {kind}"
    if t == "json_length":
        if not isinstance(actual, list | dict | str):
            return False, f"{json_type(actual)} has no length"
        return len(actual) == assertion.value, f"length {len(actual)}"
    expected = resolve(assertion.value, variables)
    # True == 1 in Python; JSON booleans and numbers must not be interchangeable.
    ok = actual == expected and isinstance(actual, bool) == isinstance(expected, bool)
    return ok, "equal" if ok else f"actual {json.dumps(mask_mapping(actual))[:200]}"


def _response_preview(response: APIResponse, body: Any) -> dict[str, Any]:
    if body is _NO_JSON:
        content: Any = mask_sensitive(response.text[:_MAX_BODY])
        kind = "text"
    else:
        content, kind = mask_mapping(body), "json"
        if len(json.dumps(content, default=str)) > _MAX_BODY:
            content, kind = json.dumps(content, default=str)[:_MAX_BODY] + " …", "text"
    return {
        "status": response.status_code,
        "elapsed_ms": round(response.elapsed_ms, 1),
        "headers": _mask_headers(response.headers),
        "size": len(response.raw.content or b""),
        "kind": kind,
        "body": content,
    }


def run_request(
    index: int,
    request: ApiRequest,
    collection: ApiCollection,
    client: APIClient,
    variables: dict[str, Any],
) -> dict[str, Any]:
    event: dict[str, Any] = {"event": "request", "step": index, "name": request.name,
                             "method": request.method, "path": request.path}  # fmt: skip
    started = _now_ms()
    try:
        prepared = prepare(request, collection, variables)
        response = send(client, prepared)
    except (MissingValueError, APIClientError, ConfigurationError) as exc:
        event.update(passed=False, error=mask_sensitive(str(exc)),
                     duration_ms=round(_now_ms() - started))  # fmt: skip
        return event

    try:
        body: Any = response.raw.json() if response.text.strip() else _NO_JSON
    except ValueError:
        body = _NO_JSON
    results = []
    for assertion in request.assertions:
        try:
            ok, message = check(assertion, response, body, variables)
        except (MissingValueError, ConfigurationError) as exc:
            ok, message = False, str(exc)
        results.append({"type": assertion.type, "description": assertion.describe(),
                        "passed": ok, "message": message})  # fmt: skip

    extracted, errors = {}, []
    for item in request.extract:
        try:
            if item.source == "header":
                value = response.headers.get(item.path)
                if value is None:
                    raise PathNotFoundError(item.path)
            else:
                if body is _NO_JSON:
                    raise PathNotFoundError(item.path)
                value = json_path(body, item.path)
        except PathNotFoundError:
            errors.append(f"could not extract '{item.var}' from {item.source} '{item.path}'")
            continue
        variables[item.var] = value
        extracted[item.var] = mask_mapping({item.var: value})[item.var]

    event.update(
        url=_mask_url(response.raw.url),
        request={
            "headers": _mask_headers(response.raw.request.headers),
            "body": mask_mapping(prepared.body),
        },
        response=_response_preview(response, body),
        assertions=results,
        extracted=extracted,
        error="; ".join(errors) or None,
        passed=all(r["passed"] for r in results) and not errors,
        duration_ms=round(_now_ms() - started),
    )
    return event


def execute(
    collection: ApiCollection,
    client: APIClient,
    writer: JsonlWriter,
    upto: int | None = None,
) -> dict[str, Any]:
    """Run requests 1..upto (all by default); returns the summary event."""
    variables: dict[str, Any] = dict(collection.variables)
    totals = {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
    started = _now_ms()
    events = []
    for index, request in enumerate(collection.requests, 1):
        if upto is not None and index > upto:
            break
        totals["total"] += 1
        if not request.enabled and index != upto:
            totals["skipped"] += 1
            event = {"event": "request", "step": index, "name": request.name,
                     "method": request.method, "path": request.path, "skipped": True}  # fmt: skip
        else:
            event = run_request(index, request, collection, client, variables)
            totals["passed" if event["passed"] else "failed"] += 1
        writer.write(event)
        events.append(event)
    summary = {"event": "summary", **totals, "duration_ms": round(_now_ms() - started),
               "status": "failed" if totals["failed"] else "passed"}  # fmt: skip
    writer.write(summary)
    return {"summary": summary, "events": events}


def write_report(path: Path, collection: ApiCollection, result: dict[str, Any], env: str) -> None:
    e = html.escape
    s = result["summary"]
    rows = []
    for ev in result["events"]:
        status = "skipped" if ev.get("skipped") else "passed" if ev["passed"] else "failed"
        checks = "".join(
            f"<li class='{'ok' if a['passed'] else 'bad'}'>{e(a['description'])} — "
            f"{e(a['message'])}</li>"
            for a in ev.get("assertions", [])
        )
        if ev.get("error"):
            checks += f"<li class='bad'>{e(ev['error'])}</li>"
        resp = ev.get("response") or {}
        target = e(ev.get("url") or ev["path"])
        rows.append(
            f"<tr><td>{ev['step']}</td><td><b>{e(ev['method'])}</b> {target}"
            f"<br><small>{e(ev['name'])}</small></td><td>{e(str(resp.get('status', '')))}</td>"
            f"<td>{e(str(resp.get('elapsed_ms', '')))}</td><td class='{status}'>{status}</td>"
            f"<td><ul>{checks}</ul></td></tr>"
        )
    path.write_text(
        "<!doctype html><meta charset='utf-8'><title>API run · " + e(collection.name) + "</title>"
        "<style>body{font:14px Segoe UI,sans-serif;margin:24px}table{border-collapse:collapse;"
        "width:100%}td,th{border:1px solid #ddd;padding:6px;vertical-align:top;text-align:left}"
        ".passed,.ok{color:#128a6a}.failed,.bad{color:#c0392b}.skipped{color:#888}"
        "ul{margin:0;padding-left:18px}</style>"
        f"<h1>API collection: {e(collection.name)}</h1><p>Environment <b>{e(env)}</b> · "
        f"{s['passed']} passed, {s['failed']} failed, {s['skipped']} skipped of {s['total']} · "
        f"{s['duration_ms']} ms</p><table><tr><th>#</th><th>Request</th><th>Status</th>"
        f"<th>ms</th><th>Result</th><th>Checks</th></tr>{''.join(rows)}</table>",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an API collection")
    parser.add_argument("--collection", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--env", default=None)
    parser.add_argument("--upto", type=int, default=None, help="run requests 1..N only")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args()

    from qa_framework.core.config_manager import get_settings

    collection = load_collection(args.collection)
    settings = get_settings(args.env)
    client = APIClient(settings.api)
    try:
        result = execute(collection, client, JsonlWriter(args.out / "events.jsonl"), args.upto)
    finally:
        client.close()
    if not args.no_report:
        write_report(args.out / "report.html", collection, result, settings.environment)
    s = result["summary"]
    print(f"{collection.name}: {s['passed']} passed, {s['failed']} failed, "
          f"{s['skipped']} skipped in {s['duration_ms']} ms")  # fmt: skip
    for event in result["events"]:
        mark = "SKIP" if event.get("skipped") else "PASS" if event["passed"] else "FAIL"
        print(f"  [{mark}] {event['step']}. {event['method']} {event['path']} - {event['name']}")
        for a in event.get("assertions", []):
            if not a["passed"]:
                print(f"         x {a['description']}: {a['message']}")
        if event.get("error"):
            print(f"         x {event['error']}")
    sys.exit(0 if s["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
