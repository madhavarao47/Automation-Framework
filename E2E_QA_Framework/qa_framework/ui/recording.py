"""Structured recording model: the JSON source of truth for recorded tests (Skill.md section 6).

A recording is a list of actions. Each element-targeting action carries several locator
candidates (best first) plus an element fingerprint, so code generation, playback and
auto-healing all work from the same data.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qa_framework.core.exceptions import ConfigurationError

SCHEMA_VERSION = 1
RECORDING_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,49}$")

TARGET_ACTIONS = {
    "click", "dblclick", "fill", "press", "check", "uncheck", "select", "hover",
    "assert_visible", "assert_hidden", "assert_text", "assert_value", "assert_enabled",
    "assert_count", "assert_snapshot",
}  # fmt: skip
PAGE_ACTIONS = {"goto", "assert_url", "assert_title", "wait_for_url", "assert_visual"}
ACTIONS = TARGET_ACTIONS | PAGE_ACTIONS
ASSERTIONS = {a for a in ACTIONS if a.startswith("assert_")}
STRATEGIES = ("testid", "role", "label", "placeholder", "text", "css", "xpath")

DEFAULT_SECRET_ENV = "UI_PASSWORD"  # noqa: S105 - an env var name, not a password
_SENSITIVE_NAME = re.compile(r"pass(word|wd|code)?|secret|token|otp|pin|cvv|card", re.IGNORECASE)


@dataclass
class Candidate:
    strategy: str
    value: str
    name: str | None = None  # accessible name, for strategy "role"
    nth: int | None = None  # index among several matches, when no unique locator exists

    def __post_init__(self) -> None:
        if self.strategy not in STRATEGIES:
            raise ConfigurationError(f"Unknown locator strategy '{self.strategy}'")
        if not isinstance(self.value, str) or not self.value:
            raise ConfigurationError("Locator value must be a non-empty string")
        if self.nth is not None and (
            isinstance(self.nth, bool) or not isinstance(self.nth, int) or self.nth < 0
        ):
            raise ConfigurationError("Locator nth must be a non-negative integer")

    def describe(self) -> str:
        """Human-readable Playwright expression, e.g. get_by_role("button", name="Login")."""
        return to_python(self, receiver="page")


@dataclass
class Target:
    name: str
    candidates: list[Candidate]
    fingerprint: dict[str, Any] = field(default_factory=dict)

    @property
    def primary(self) -> Candidate:
        return self.candidates[0]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Target:
        candidates = [
            Candidate(c["strategy"], c["value"], c.get("name"), c.get("nth"))
            for c in data.get("candidates", [])
        ]
        if not candidates:
            raise ConfigurationError("A target needs at least one locator candidate")
        return cls(
            str(data.get("name") or "element")[:80], candidates, data.get("fingerprint") or {}
        )


@dataclass
class Action:
    type: str
    target: Target | None = None
    value: Any = None
    secret: str | None = None  # env var holding the value; the value itself is never stored
    url: str | None = None
    timestamp: str | None = None
    enabled: bool = True
    note: str = ""
    options: dict[str, Any] = field(default_factory=dict)  # assert_visual: mask, thresholds

    def __post_init__(self) -> None:
        if self.type not in ACTIONS:
            raise ConfigurationError(f"Unknown action type '{self.type}'")
        if self.type in TARGET_ACTIONS and self.target is None:
            raise ConfigurationError(f"Action '{self.type}' requires a target element")
        if self.type == "assert_visual":
            self.value = _visual_name(self.value)
            self.options = _visual_options(self.options)
        elif self.options:
            raise ConfigurationError(f"Action '{self.type}' does not take options")
        if self.secret is not None:
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", self.secret):
                raise ConfigurationError("Secret must be an environment variable name")
            self.value = None
        if self.type == "assert_count":
            self.value = int(self.value or 0)
        elif self.type == "select" and isinstance(self.value, list):
            self.value = [str(v) for v in self.value]
        elif self.value is not None:
            self.value = str(self.value)

    @property
    def locator(self) -> str:
        return self.target.primary.describe() if self.target else ""

    @property
    def strategy(self) -> str:
        return self.target.primary.strategy if self.target else ""

    def display_value(self) -> str:
        if self.secret:
            return f"${{{self.secret}}}"
        if self.type in ("goto", "wait_for_url"):
            return self.url or self.value or ""
        if isinstance(self.value, list):
            return ", ".join(self.value)
        return "" if self.value is None else str(self.value)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Action:
        target = Target.from_dict(data["target"]) if data.get("target") else None
        return cls(
            type=data.get("type", ""),
            target=target,
            value=data.get("value"),
            secret=data.get("secret") or None,
            url=data.get("url"),
            timestamp=data.get("timestamp"),
            enabled=bool(data.get("enabled", True)),
            note=str(data.get("note", ""))[:200],
            options=data.get("options") or {},
        )


_VISUAL_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")


def _visual_name(value: Any) -> str:
    name = str(value or "").strip().lower()
    if not _VISUAL_NAME.fullmatch(name):
        raise ConfigurationError("Visual check name: lowercase letters, digits, '_', '-', '.'")
    return name


def _visual_options(options: Any) -> dict[str, Any]:
    if not isinstance(options, dict):
        raise ConfigurationError("Visual options must be an object")
    unknown = set(options) - {"mask", "max_diff_percent", "pixel_threshold", "full_page"}
    if unknown:
        raise ConfigurationError(f"Unknown visual options: {sorted(unknown)}")
    clean: dict[str, Any] = {}
    mask = options.get("mask") or []
    if isinstance(mask, str):
        mask = [m.strip() for m in mask.split(",")]
    if not isinstance(mask, list) or len(mask) > 20:
        raise ConfigurationError("mask must be a list of at most 20 CSS selectors")
    clean["mask"] = [str(m)[:200] for m in mask if str(m).strip()]
    try:
        clean["max_diff_percent"] = float(options.get("max_diff_percent", 0.1))
        clean["pixel_threshold"] = float(options.get("pixel_threshold", 0.1))
    except (TypeError, ValueError) as exc:
        raise ConfigurationError("Visual thresholds must be numbers") from exc
    if not 0 <= clean["max_diff_percent"] <= 100 or not 0 <= clean["pixel_threshold"] <= 1:
        raise ConfigurationError("max_diff_percent must be 0-100 and pixel_threshold 0-1")
    clean["full_page"] = bool(options.get("full_page", True))
    return clean


@dataclass
class Recording:
    name: str
    start_url: str
    browser: str = "chromium"
    language: str = "python"
    framework: str = "pytest"
    actions: list[Action] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: _now())
    updated_at: str = field(default_factory=lambda: _now())
    source: str = "structured"  # structured | imported
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_recording_name(self.name)
        if not self.start_url.startswith(("http://", "https://")):
            raise ConfigurationError("start_url must be an http(s) URL")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for index, (action, raw) in enumerate(zip(self.actions, data["actions"], strict=True), 1):
            raw["step"] = index
            raw["locator"] = action.locator
            raw["strategy"] = action.strategy
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Recording:
        if not isinstance(data, dict):
            raise ConfigurationError("Recording must be a JSON object")
        actions = data.get("actions", [])
        if not isinstance(actions, list) or len(actions) > 2000:
            raise ConfigurationError("'actions' must be a list of at most 2000 items")
        return cls(
            name=str(data.get("name") or data.get("recording_name") or ""),
            start_url=str(data.get("start_url", "")),
            browser=str(data.get("browser", "chromium")),
            language=str(data.get("language", "python")),
            framework=str(data.get("framework", "pytest")),
            actions=[Action.from_dict(a) for a in actions],
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
            source=str(data.get("source", "structured")),
        )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def validate_recording_name(name: str) -> str:
    if not RECORDING_NAME_PATTERN.fullmatch(name or ""):
        raise ConfigurationError(
            "Recording name: 1-50 chars of lowercase letters, digits and underscores, "
            "starting with a letter"
        )
    return name


# --------------------------------------------------------------------------- persistence
def save_recording(path: Path, recording: Recording) -> None:
    recording.updated_at = _now()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recording.to_dict(), indent=2), encoding="utf-8")


def load_recording(path: Path) -> Recording:
    try:
        return Recording.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"Cannot read recording {path.name}: {exc}") from exc


# --------------------------------------------------------------------------- locator code
def _lit(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def to_python(candidate: Candidate, receiver: str = "page") -> str:
    nth = "" if candidate.nth is None else f".nth({candidate.nth})"
    return _to_python(candidate, receiver) + nth


def _to_python(candidate: Candidate, receiver: str) -> str:
    s, v = candidate.strategy, _lit(candidate.value)
    if s == "testid":
        return f"{receiver}.get_by_test_id({v})"
    if s == "role":
        name = f", name={_lit(candidate.name)}, exact=True" if candidate.name else ""
        return f"{receiver}.get_by_role({v}{name})"
    if s == "label":
        return f"{receiver}.get_by_label({v}, exact=True)"
    if s == "placeholder":
        return f"{receiver}.get_by_placeholder({v}, exact=True)"
    if s == "text":
        return f"{receiver}.get_by_text({v}, exact=True)"
    if s == "xpath":
        return f"{receiver}.locator({_lit('xpath=' + candidate.value)})"
    return f"{receiver}.locator({v})"


def to_locator(page: Any, candidate: Candidate) -> Any:
    """Build a Playwright Locator for a candidate (``page`` may be a Page or Frame)."""
    locator = _to_locator(page, candidate)
    return locator if candidate.nth is None else locator.nth(candidate.nth)


def _to_locator(page: Any, candidate: Candidate) -> Any:
    s, v = candidate.strategy, candidate.value
    if s == "testid":
        return page.get_by_test_id(v)
    if s == "role":
        return (
            page.get_by_role(v, name=candidate.name, exact=True)
            if candidate.name
            else (page.get_by_role(v))
        )
    if s == "label":
        return page.get_by_label(v, exact=True)
    if s == "placeholder":
        return page.get_by_placeholder(v, exact=True)
    if s == "text":
        return page.get_by_text(v, exact=True)
    if s == "xpath":
        return page.locator(f"xpath={v}")
    return page.locator(v)


# --------------------------------------------------------------------------- recorder events
def _is_sensitive(target: Target) -> bool:
    fp = target.fingerprint
    if str(fp.get("type", "")).lower() == "password":
        return True
    keys = (fp.get("id"), fp.get("name"), fp.get("testid"), fp.get("placeholder"), target.name)
    return any(_SENSITIVE_NAME.search(str(k)) for k in keys if k)


def actions_from_events(events: list[dict[str, Any]], start_url: str) -> list[Action]:
    """Convert raw recorder events into clean actions.

    - first action is always ``goto start_url``
    - consecutive fills of the same field collapse into the last one
    - a dblclick replaces the two clicks the browser fired before it
    - values typed into sensitive fields are dropped and replaced by an env-var reference
    - later URL changes are kept as disabled ``wait_for_url`` steps (informational), except
      address-bar navigations, which become ``goto`` steps
    """
    actions: list[Action] = [Action("goto", url=start_url, value=start_url)]
    for event in events:
        kind = event.get("action")
        if kind not in ACTIONS and kind != "navigate":
            continue
        ts = event.get("timestamp")
        url = event.get("url")
        if kind == "navigate":
            if url and url != actions[-1].url and url.rstrip("/") != start_url.rstrip("/"):
                if event.get("typed"):
                    actions.append(
                        Action("goto", url=url, value=url, timestamp=ts,
                               note="Address-bar navigation while recording")
                    )  # fmt: skip
                    continue
                actions.append(
                    Action("wait_for_url", url=url, value=url, timestamp=ts, enabled=False,
                           note="URL change observed while recording")
                )  # fmt: skip
            continue

        target = Target.from_dict(event["target"]) if event.get("target") else None
        if kind in TARGET_ACTIONS and target is None:
            continue
        secret = None
        value = event.get("value")
        if (
            target
            and kind in ("fill", "assert_value")
            and (event.get("secret") or _is_sensitive(target))
        ):
            secret, value = DEFAULT_SECRET_ENV, None
        action = Action(kind, target=target, value=value, secret=secret, url=url, timestamp=ts)

        last = actions[-1] if actions else None
        same_target = (
            last is not None and last.target is not None and target is not None
            and last.target.primary == target.primary
        )  # fmt: skip
        if kind == "fill" and last and last.type == "fill" and same_target:
            actions[-1] = action
            continue
        if kind == "dblclick":
            while (
                actions
                and actions[-1].type == "click"
                and actions[-1].target
                and target
                and (actions[-1].target.primary == target.primary)
            ):
                actions.pop()
        actions.append(action)
    return actions
