"""Recording review (Skill.md 10, step 1): flag what to refactor before trusting a recording."""

from __future__ import annotations

import itertools
import re
from dataclasses import asdict, dataclass

from qa_framework.ui.recording import ASSERTIONS, Action, Recording

_POSITIONAL = re.compile(r":nth-(of-type|child)\(|\s>\s.*\s>\s")


@dataclass
class Finding:
    severity: str  # warning | info
    kind: str
    step: int | None
    message: str


def _weak(action: Action) -> str | None:
    if action.target is None:
        return None
    primary = action.target.primary
    if primary.strategy == "xpath":
        return "XPath locator"
    if primary.nth is not None:
        return "position-based locator (several elements match; pinned by index)"
    if primary.strategy == "css" and _POSITIONAL.search(primary.value):
        return "position-based CSS path"
    if primary.strategy == "text" and len(primary.value) <= 2:
        return "very short text locator"
    return None


def review(recording: Recording) -> list[dict]:
    findings: list[Finding] = []
    actions = recording.actions
    enabled = [(i, a) for i, a in enumerate(actions, 1) if a.enabled]

    def add(severity: str, kind: str, step: int | None, message: str) -> None:
        findings.append(Finding(severity, kind, step, message))

    if not any(a.type in ASSERTIONS for _, a in enabled):
        add("warning", "missing_assertions", None,
            "No assertions: the test can pass without verifying any outcome. "
            "Add Visible/Text/URL assertions for the expected results.")  # fmt: skip

    for step, action in enabled:
        if reason := _weak(action):
            better = next((c for c in action.target.candidates[1:] if c.strategy != "css"), None)
            hint = f" Consider {better.describe()}." if better else ""
            add(
                "warning", "weak_locator", step, f"Weak locator ({reason}): {action.locator}.{hint}"
            )
        if action.target and len(action.target.candidates) == 1:
            add("info", "single_locator", step,
                "Only one locator recorded; there is no fallback if it changes.")  # fmt: skip
        if action.type == "fill" and action.value and not action.secret:
            message = f"Hardcoded value {action.value!r}: Convert to POM moves it to test_data/."
            add("info", "hardcoded_value", step, message)

    for (step_a, a), (step_b, b) in itertools.pairwise(enabled):
        a_target = a.target.primary if a.target else None
        b_target = b.target.primary if b.target else None
        same = a.type == b.type and a.value == b.value and a.secret == b.secret
        if same and a_target == b_target and a.type not in ("click", "press"):
            add("warning", "duplicate_action", step_b, f"Step {step_b} repeats step {step_a}.")
        if a.type == "goto" and b.type == "goto":
            add("warning", "redundant_navigation", step_b,
                f"Step {step_b} navigates again right after step {step_a}.")  # fmt: skip

    disabled = len(actions) - len(enabled)
    if disabled:
        add("info", "disabled_steps", None,
            f"{disabled} disabled step(s) are kept for reference and not executed.")  # fmt: skip
    return [asdict(f) for f in findings]
