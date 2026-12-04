"""Executes recording actions against a live page; shared by the player (and later the debugger)."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from qa_framework.ui.healing import Healer, HealEvent, HealingError
from qa_framework.ui.recording import ASSERTIONS, Action, to_locator
from qa_framework.ui.visual import (
    baseline_key,
    compare_on_page,
    now,
    scratch_page,
    stable_screenshot,
    write_meta,
)


class StepError(Exception):
    """A step failed; ``category`` is one of the Skill.md 8 error types."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category


def _secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise StepError(
            "configuration", f"Environment variable {name} is not set (add it to the project .env)"
        )
    return value


def _url_pattern(url: str) -> str | re.Pattern[str]:
    if "?" in url or "#" in url:
        return re.compile("^" + re.escape(url.split("?", 1)[0].split("#", 1)[0]))
    return url


def classify(exc: BaseException, action: Action) -> StepError:
    message = str(exc).split("\nCall log:", 1)[0].strip()
    lowered = message.lower()
    if isinstance(exc, StepError):
        return exc
    if isinstance(exc, HealingError):
        return StepError("locator_not_found", message)
    if isinstance(exc, AssertionError) or action.type.startswith("assert_"):
        return StepError("assertion", message or "Assertion failed")
    if "strict mode violation" in lowered:
        count = re.search(r"resolved to (\d+) elements", message)
        found = f" ({count.group(1)} elements)" if count else ""
        return StepError("multiple_matches", f"Locator matched more than one element{found}")
    if action.type in ("goto", "wait_for_url") and isinstance(exc, PlaywrightError):
        return StepError("navigation", message)
    if "not visible" in lowered or "element is outside of the viewport" in lowered:
        return StepError("not_visible", message)
    if isinstance(exc, PlaywrightTimeoutError):
        if "waiting for" in lowered and ("locator" in lowered or "get_by" in lowered):
            name = action.target.name if action.target else "element"
            return StepError("locator_not_found", f"Element '{name}' not found in time")
        return StepError("timeout", message)
    return StepError("error", message)


def locate(page: Page, action: Action) -> Any:
    assert action.target is not None
    return to_locator(page, action.target.primary)


UNHEALED = frozenset({"assert_hidden", "assert_count"})


@dataclass
class VisualContext:
    baselines_dir: Path
    out_dir: Path
    browser: str


def visual_check(page: Page, action: Action, ctx: VisualContext, step: int) -> dict[str, Any]:
    """Compare the page with its baseline; create the baseline on first use."""
    opts = action.options
    viewport = page.viewport_size or {"width": 0, "height": 0}
    key = baseline_key(str(action.value), ctx.browser, viewport["width"], viewport["height"])
    baseline = ctx.baselines_dir / f"{key}.png"
    actual = ctx.out_dir / "visual" / f"{step:03d}-actual.png"
    stable_screenshot(page, actual, full_page=opts.get("full_page", True), mask=opts.get("mask"))
    if not baseline.is_file():
        baseline.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(actual, baseline)
        write_meta(baseline, {"name": action.value, "browser": ctx.browser, "viewport": viewport,
                              "mask": opts.get("mask", []), "created_at": now(),
                              "source": f"playback step {step}"})  # fmt: skip
        return {"baseline": key, "created": True, "actual": actual.name}
    compare_page = scratch_page(page)
    try:
        result = compare_on_page(
            compare_page, baseline, actual, ctx.out_dir / "visual" / f"{step:03d}-diff.png",
            opts.get("pixel_threshold", 0.1), opts.get("max_diff_percent", 0.1),
        )  # fmt: skip
    finally:
        compare_page.close()
    info = {"baseline": key, "created": False, "actual": actual.name, **asdict(result)}
    if not result.passed:
        raise VisualMismatchError(result.message(), info)
    return info


class VisualMismatchError(StepError):
    def __init__(self, message: str, info: dict[str, Any]) -> None:
        super().__init__("visual", message)
        self.info = info


def perform(page: Page, action: Action, healer: Healer | None = None) -> HealEvent | None:
    """Run one action with Playwright auto-waiting (no fixed sleeps); return a heal, if any."""
    t = action.type
    value: Any = _secret(action.secret) if action.secret else action.value
    if t == "goto":
        page.goto(action.url or str(value))
        return None
    if t == "wait_for_url":
        page.wait_for_url(_url_pattern(action.url or str(value)))
        return None
    if t == "assert_url":
        expect(page).to_have_url(_url_pattern(str(value or action.url)))
        return None
    if t == "assert_title":
        expect(page).to_have_title(str(value or ""))
        return None
    if t == "assert_visual":
        raise StepError("configuration", "Visual checks need a VisualContext (use visual_check)")

    heal = None
    # An absent element satisfies assert_hidden, so it must not be "healed" onto another one;
    # assert_count targets many elements, while healing resolves exactly one.
    if healer is None or t in UNHEALED:
        locator = locate(page, action)
    else:
        assert action.target is not None
        locator, heal = healer.resolve(page, action.target, allow_fuzzy=t not in ASSERTIONS)
    if t == "click":
        locator.click()
    elif t == "dblclick":
        locator.dblclick()
    elif t == "hover":
        locator.hover()
    elif t == "fill":
        locator.fill(str(value or ""))
    elif t == "press":
        locator.press(str(value))
    elif t == "check":
        locator.check()
    elif t == "uncheck":
        locator.uncheck()
    elif t == "select":
        locator.select_option(value)
    elif t == "assert_visible":
        expect(locator).to_be_visible()
    elif t == "assert_hidden":
        expect(locator).to_be_hidden()
    elif t == "assert_text":
        expect(locator).to_have_text(str(value or ""))
    elif t == "assert_value":
        expect(locator).to_have_value(str(value or ""))
    elif t == "assert_enabled":
        expect(locator).to_be_enabled()
    elif t == "assert_count":
        expect(locator).to_have_count(int(value or 0))
    elif t == "assert_snapshot":
        expect(locator).to_match_aria_snapshot(str(value or ""))
    else:
        raise StepError("error", f"Unsupported action '{t}'")
    return heal


def inspect_locator(page: Page, action: Action) -> list[dict[str, Any]]:
    """Locator inspection (Skill.md 5.4): match count and visibility for every candidate."""
    assert action.target is not None
    results = []
    for candidate in action.target.candidates:
        try:
            locator = to_locator(page, candidate)
            count = locator.count()
            visible = count > 0 and locator.first.is_visible()
            error = None
        except PlaywrightError as exc:
            count, visible, error = 0, False, str(exc).splitlines()[0]
        results.append(
            {
                "strategy": candidate.strategy,
                "expression": candidate.describe(),
                "count": count,
                "visible": visible,
                "unique": count == 1,
                "error": error,
            }
        )
    return results
