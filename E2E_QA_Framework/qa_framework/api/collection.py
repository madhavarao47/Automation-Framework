"""API collections: requests with assertions and variable chaining, saved as JSON.

A collection is the API counterpart of a UI recording. Values are never stored for secrets:
tokens, passwords and API keys are references, either ``${ENV_VAR}`` (read from the project's
``.env`` at run time) or ``{{variable}}`` (extracted from an earlier response).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import project_root

COLLECTIONS_DIR = "api_collections"
SCHEMAS_DIR = Path("api") / "schemas"

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
AUTH_TYPES = ("inherit", "none", "bearer", "basic", "api_key")
JSON_TYPES = ("string", "number", "integer", "boolean", "array", "object", "null")
ASSERTION_TYPES = {
    "status": "Status code is one of",
    "response_time": "Response time below (ms)",
    "header": "Header contains",
    "json_equals": "JSON value equals",
    "json_exists": "JSON path exists",
    "json_type": "JSON value type is",
    "json_length": "JSON array/object length is",
    "body_contains": "Body contains text",
    "schema": "Matches JSON schema",
}
SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie", "x-api-key", "api-key"}
SENSITIVE_KEY = re.compile(r"pass(word|wd)?|secret|token|api[_-]?key|otp|pin|cvv", re.IGNORECASE)

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
_VAR_NAME = re.compile(r"^[A-Za-z_]\w{0,49}$")
_SCHEMA_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")
_REFERENCE = re.compile(r"^(\$\{[A-Z][A-Z0-9_]{0,63}\}|\{\{[A-Za-z_]\w{0,49}\}\})$")
_PLACEHOLDER = re.compile(r"\{\{([A-Za-z_]\w*)\}\}|\$\{([A-Z][A-Z0-9_]*)\}")
_PATH_TOKEN = re.compile(r"\.?([A-Za-z_$][\w$-]*)|\[(\d+)\]|\[\"([^\"]+)\"\]")


def validate_name(name: str) -> str:
    if not _NAME.fullmatch(name or ""):
        raise ConfigurationError("Collection name: lowercase letters, digits, underscores")
    return name


def validate_schema_name(name: str) -> str:
    if not _SCHEMA_NAME.fullmatch(name or ""):
        raise ConfigurationError("Schema name: lowercase letters, digits, '_' and '-'")
    return name


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _require_reference(value: Any, what: str) -> str:
    if not isinstance(value, str) or not _REFERENCE.fullmatch(value.strip()):
        raise ConfigurationError(
            f"{what} must be a reference like ${{API_TOKEN}} (from .env) or {{{{token}}}} "
            "(extracted earlier); secret values are never stored"
        )
    return value.strip()


def _check_secret_literals(value: Any, where: str) -> None:
    """Reject literal secrets in a JSON body; references and non-strings are fine."""
    if isinstance(value, dict):
        for key, item in value.items():
            if SENSITIVE_KEY.search(str(key)) and isinstance(item, str) and item:
                _require_reference(item, f"{where}.{key}")
            _check_secret_literals(item, f"{where}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_secret_literals(item, f"{where}[{index}]")


@dataclass
class Auth:
    type: str = "inherit"
    token: str = ""  # bearer
    username: str = ""  # basic
    password: str = ""  # basic
    header: str = "X-API-Key"  # api_key
    value: str = ""  # api_key

    def __post_init__(self) -> None:
        if self.type not in AUTH_TYPES:
            raise ConfigurationError(f"Auth type must be one of {AUTH_TYPES}")
        if self.type == "bearer":
            self.token = _require_reference(self.token, "Bearer token")
        elif self.type == "basic":
            if not str(self.username).strip():
                raise ConfigurationError("Basic auth needs a username")
            self.password = _require_reference(self.password, "Basic auth password")
        elif self.type == "api_key":
            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", self.header or ""):
                raise ConfigurationError("API key header name is invalid")
            self.value = _require_reference(self.value, "API key")

    @classmethod
    def from_dict(cls, data: Any) -> Auth:
        data = data if isinstance(data, dict) else {}
        keys = ("type", "token", "username", "password", "header", "value")
        return cls(**{k: str(data[k]) for k in keys if data.get(k) is not None})


@dataclass
class Assertion:
    type: str
    path: str = ""  # JSON path, or header name for "header"
    value: Any = None

    def __post_init__(self) -> None:
        if self.type not in ASSERTION_TYPES:
            raise ConfigurationError(f"Unknown assertion '{self.type}'")
        self.path = str(self.path or "").strip()
        if self.type == "status":
            values = self.value if isinstance(self.value, list) else str(self.value).split(",")
            try:
                self.value = [int(str(v).strip()) for v in values if str(v).strip()]
            except ValueError as exc:
                raise ConfigurationError("Status codes must be numbers, e.g. 200,201") from exc
            if not self.value or any(not 100 <= v <= 599 for v in self.value):
                raise ConfigurationError("Status codes must be between 100 and 599")
        elif self.type in ("response_time", "json_length"):
            try:
                self.value = int(self.value)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(f"'{self.type}' needs a whole number") from exc
        elif self.type == "json_type":
            if self.value not in JSON_TYPES:
                raise ConfigurationError(f"JSON type must be one of {JSON_TYPES}")
        elif self.type == "schema":
            self.value = validate_schema_name(str(self.value or ""))
        elif self.type in ("header", "body_contains"):
            self.value = str(self.value or "")
        if self.type == "header" and not self.path:
            raise ConfigurationError("Header assertion needs a header name")
        if self.type in ("json_equals", "json_exists", "json_type") and not self.path:
            raise ConfigurationError(f"'{self.type}' needs a JSON path, e.g. data.items[0].id")

    def describe(self) -> str:
        label = ASSERTION_TYPES[self.type]
        if self.type in ("status", "response_time", "body_contains", "schema"):
            return f"{label} {self.value}"
        if self.type == "json_exists":
            return f"{label}: {self.path}"
        return f"{label}: {self.path or '<root>'} = {json.dumps(self.value)}"


@dataclass
class Extract:
    var: str
    path: str = ""
    source: str = "json"  # json | header

    def __post_init__(self) -> None:
        if not _VAR_NAME.fullmatch(self.var or ""):
            raise ConfigurationError("Variable names: letters, digits and '_'")
        if self.source not in ("json", "header"):
            raise ConfigurationError("Extract source must be 'json' or 'header'")
        if self.source == "header" and not self.path:
            raise ConfigurationError("Header extraction needs a header name")


@dataclass
class ApiRequest:
    name: str
    method: str = "GET"
    path: str = "/"
    params: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None
    auth: Auth = field(default_factory=Auth)
    assertions: list[Assertion] = field(default_factory=list)
    extract: list[Extract] = field(default_factory=list)
    enabled: bool = True

    def __post_init__(self) -> None:
        self.name = str(self.name or "").strip()[:80] or f"{self.method} {self.path}"
        self.method = str(self.method).upper()
        if self.method not in METHODS:
            raise ConfigurationError(f"Method must be one of {METHODS}")
        if not isinstance(self.path, str) or not self.path.strip():
            raise ConfigurationError("Request path or URL is required")
        self.path = self.path.strip()
        if "://" in self.path and not self.path.startswith(("http://", "https://")):
            raise ConfigurationError("Absolute URLs must use http or https")
        for label, mapping in (("params", self.params), ("headers", self.headers)):
            if not isinstance(mapping, dict):
                raise ConfigurationError(f"'{label}' must be an object")
        self.params = {str(k): str(v) for k, v in self.params.items() if str(k).strip()}
        self.headers = {str(k).strip(): str(v) for k, v in self.headers.items() if str(k).strip()}
        for key, value in self.headers.items():
            if key.lower() in SENSITIVE_HEADERS:
                _require_reference(value, f"Header '{key}'")
        for key, value in self.params.items():
            if SENSITIVE_KEY.search(key):
                _require_reference(value, f"Query parameter '{key}'")
        _check_secret_literals(self.body, "body")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApiRequest:
        if not isinstance(data, dict):
            raise ConfigurationError("Each request must be an object")
        return cls(
            name=str(data.get("name") or ""),
            method=str(data.get("method") or "GET"),
            path=str(data.get("path") or ""),
            params=data.get("params") or {},
            headers=data.get("headers") or {},
            body=data.get("body"),
            auth=Auth.from_dict(data.get("auth")),
            assertions=[
                Assertion(str(a.get("type", "")), a.get("path", ""), a.get("value"))
                for a in data.get("assertions") or []
            ],
            extract=[
                Extract(str(e.get("var", "")), str(e.get("path", "")), str(e.get("source", "json")))
                for e in data.get("extract") or []
            ],
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class ApiCollection:
    name: str
    description: str = ""
    auth: Auth = field(default_factory=lambda: Auth("none"))
    variables: dict[str, Any] = field(default_factory=dict)
    requests: list[ApiRequest] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        validate_name(self.name)
        self.description = str(self.description or "")[:500]
        if self.auth.type == "inherit":
            self.auth = Auth("none")
        if not isinstance(self.variables, dict):
            raise ConfigurationError("'variables' must be an object")
        for key, value in self.variables.items():
            if not _VAR_NAME.fullmatch(str(key)):
                raise ConfigurationError(f"Invalid variable name '{key}'")
            if SENSITIVE_KEY.search(str(key)) and isinstance(value, str) and value:
                _require_reference(value, f"Variable '{key}'")
        if len(self.requests) > 200:
            raise ConfigurationError("A collection holds at most 200 requests")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> ApiCollection:
        if not isinstance(data, dict):
            raise ConfigurationError("Collection must be a JSON object")
        requests = data.get("requests") or []
        if not isinstance(requests, list):
            raise ConfigurationError("'requests' must be a list")
        return cls(
            name=str(data.get("name") or ""),
            description=str(data.get("description") or ""),
            auth=Auth.from_dict(data.get("auth") or {"type": "none"}),
            variables=data.get("variables") or {},
            requests=[ApiRequest.from_dict(r) for r in requests],
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
        )


def save_collection(path: Path, collection: ApiCollection) -> None:
    collection.updated_at = _now()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(collection.to_dict(), indent=2) + "\n", encoding="utf-8")


def load_collection(path: Path) -> ApiCollection:
    try:
        return ApiCollection.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"{path.name} is not valid JSON: {exc}") from exc


# --------------------------------------------------------------------------- run-time helpers
class MissingValueError(ConfigurationError):
    pass


def _lookup(name: str | None, env: str | None, variables: dict[str, Any]) -> Any:
    if name is not None:
        if name not in variables:
            raise MissingValueError(f"Variable '{{{{{name}}}}}' is not set (extract it earlier)")
        return variables[name]
    assert env is not None
    if env not in os.environ:
        raise MissingValueError(f"Environment variable '{env}' is not set (add it to .env)")
    return os.environ[env]


def resolve(value: Any, variables: dict[str, Any]) -> Any:
    """Substitute ``{{var}}`` and ``${ENV}``; a string that is only a placeholder keeps its type."""
    if isinstance(value, dict):
        return {k: resolve(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, variables) for v in value]
    if not isinstance(value, str):
        return value
    whole = _PLACEHOLDER.fullmatch(value)
    if whole:
        return _lookup(whole.group(1), whole.group(2), variables)
    return _PLACEHOLDER.sub(lambda m: str(_lookup(m.group(1), m.group(2), variables)), value)


class PathNotFoundError(KeyError):
    pass


def parse_path(path: str) -> list[str | int]:
    text = (path or "").strip()
    if text in ("", "$"):
        return []
    text = text[2:] if text.startswith("$.") else text[1:] if text.startswith("$[") else text
    tokens: list[str | int] = []
    position = 0
    while position < len(text):
        match = _PATH_TOKEN.match(text, position)
        if not match or match.end() == position:
            raise ConfigurationError(f"Invalid JSON path '{path}' near '{text[position:]}'")
        name, index, quoted = match.groups()
        tokens.append(int(index) if index is not None else quoted if quoted is not None else name)
        position = match.end()
    return tokens


def json_path(document: Any, path: str) -> Any:
    """Dotted path with indexes, e.g. ``products[0].id`` or ``$.data["full-name"]``."""
    current = document
    for token in parse_path(path):
        if isinstance(token, int):
            if not isinstance(current, list) or token >= len(current):
                raise PathNotFoundError(path)
            current = current[token]
        elif isinstance(current, dict) and token in current:
            current = current[token]
        else:
            raise PathNotFoundError(path)
    return current


def json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "array" if isinstance(value, list) else "object"


def auth_for(request: ApiRequest, collection_auth: Auth) -> Auth:
    return collection_auth if request.auth.type == "inherit" else request.auth


def schema_dir() -> Path:
    return project_root() / SCHEMAS_DIR


def load_schema(name: str) -> dict[str, Any]:
    path = schema_dir() / f"{validate_schema_name(name)}.json"
    if not path.is_file():
        raise ConfigurationError(f"Schema '{name}' not found in {SCHEMAS_DIR.as_posix()}/")
    return json.loads(path.read_text(encoding="utf-8"))


def infer_schema(sample: Any) -> dict[str, Any]:
    """Draft 2020-12 schema describing the shape (not the values) of a sample response."""

    def shape(value: Any) -> dict[str, Any]:
        kind = json_type(value)
        if kind == "object":
            return {
                "type": "object",
                "properties": {k: shape(v) for k, v in value.items()},
                "required": sorted(value),
            }
        if kind == "array":
            return {"type": "array", "items": shape(value[0])} if value else {"type": "array"}
        if kind == "integer":
            return {"type": "integer"}
        if kind == "number":
            return {"type": "number"}
        return {"type": kind}

    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **shape(sample)}
