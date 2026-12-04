"""Tests for recording review findings (Skill.md 10, step 1)."""

from __future__ import annotations

from qa_framework.ui.recording import Action, Candidate, Recording, Target
from qa_framework.ui.review import review

URL = "https://shop.test/"


def _t(*candidates: Candidate) -> Target:
    return Target("el", list(candidates), {"tag": "button"})


def kinds(recording: Recording) -> set[str]:
    return {f["kind"] for f in review(recording)}


def test_flags_missing_assertions_weak_locators_duplicates_and_hardcoded_values() -> None:
    weak = _t(
        Candidate("css", "body > div:nth-of-type(2) > button"), Candidate("role", "button", "Go")
    )
    recording = Recording("r", URL, actions=[
        Action("goto", url=URL, value=URL),
        Action("goto", url=URL, value=URL),
        Action("fill", target=_t(Candidate("testid", "q")), value="shoes"),
        Action("fill", target=_t(Candidate("testid", "q")), value="shoes"),
        Action("click", target=weak),
    ])  # fmt: skip

    found = review(recording)
    assert {f["kind"] for f in found} >= {
        "missing_assertions", "redundant_navigation", "duplicate_action",
        "hardcoded_value", "weak_locator", "single_locator",
    }  # fmt: skip
    weak_finding = next(f for f in found if f["kind"] == "weak_locator")
    assert weak_finding["step"] == 5
    assert 'get_by_role("button", name="Go"' in weak_finding["message"]


def test_clean_recording_has_no_warnings() -> None:
    target = _t(Candidate("testid", "login"), Candidate("role", "button", "Login"))
    recording = Recording("r", URL, actions=[
        Action("goto", url=URL, value=URL),
        Action("click", target=target),
        Action("assert_url", value=URL + "home"),
    ])  # fmt: skip

    assert not [f for f in review(recording) if f["severity"] == "warning"]
