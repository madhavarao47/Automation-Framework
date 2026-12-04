"""Unit tests for the structured recording model and code generation (no browser)."""

from __future__ import annotations

import json

import pytest

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.ui.codegen import (
    CodeOptions,
    convert_to_pom,
    ensure_supported,
    generate_test,
    validate_python,
)
from qa_framework.ui.recording import Action, Candidate, Recording, actions_from_events

URL = "https://shop.test/"


def target(testid: str, label: str, fingerprint: dict | None = None) -> dict:
    return {
        "name": label,
        "candidates": [
            {"strategy": "testid", "value": testid},
            {"strategy": "role", "value": "button", "name": label},
        ],
        "fingerprint": {"tag": "button", **(fingerprint or {})},
    }


def event(action: str, tid: str = "x", label: str = "X", url: str = URL, **extra) -> dict:
    return {
        "action": action,
        "target": target(tid, label, extra.pop("fp", None)),
        "url": url,
        **extra,
    }


PASSWORD_FP = {"tag": "input", "type": "password"}


def test_address_bar_navigation_becomes_goto() -> None:
    other = "https://shop.test/about"
    actions = actions_from_events([
        {"action": "navigate", "url": "https://shop.test/cart", "typed": False},
        {"action": "navigate", "url": other, "typed": True},
    ], URL)  # fmt: skip
    assert [(a.type, a.enabled) for a in actions] == [
        ("goto", True), ("wait_for_url", False), ("goto", True)
    ]  # fmt: skip
    assert actions[2].url == other


def test_nth_candidate_is_validated_and_generated() -> None:
    with pytest.raises(ConfigurationError):
        Candidate("role", "button", "Add", -1)
    data = target("x", "Add")
    data["candidates"] = [{"strategy": "role", "value": "button", "name": "Add", "nth": 1}]
    rec = Recording.from_dict({"name": "rows", "start_url": URL, "actions": [
        {"type": "goto", "url": URL},
        {"type": "click", "target": data},
    ]})  # fmt: skip
    assert rec.actions[1].target.primary.nth == 1
    expected = 'page.get_by_role("button", name="Add", exact=True).nth(1).click()'
    assert expected in generate_test(rec, CodeOptions(comments=False))
    assert any(".nth(1)" in f.content for f in convert_to_pom(rec).pages)


def test_events_become_clean_actions() -> None:
    events = [
        {"action": "navigate", "url": URL},
        event("fill", "username", "Username", value="stand", fp={"tag": "input"}),
        event("fill", "username", "Username", value="standard_user", fp={"tag": "input"}),
        event("fill", "password", "Password", value="hunter2", fp=PASSWORD_FP),
        event("click", "row", "Row"),
        event("click", "row", "Row"),
        event("dblclick", "row", "Row"),
        {"action": "navigate", "url": "https://shop.test/inventory.html"},
        event("assert_text", "title", "Title", value="Products",
              url="https://shop.test/inventory.html"),
    ]  # fmt: skip

    actions = actions_from_events(events, URL)

    assert [a.type for a in actions] == [
        "goto", "fill", "fill", "dblclick", "wait_for_url", "assert_text",
    ]  # fmt: skip
    assert actions[1].value == "standard_user"
    assert actions[2].secret == "UI_PASSWORD"
    assert actions[2].value is None
    assert actions[4].enabled is False
    assert "hunter2" not in json.dumps(Recording("r", URL, actions=actions).to_dict())


@pytest.mark.parametrize("field", [{"name": "card-number"}, {"id": "otp"}, {"testid": "user-pin"}])
def test_sensitive_field_names_are_redacted(field: dict) -> None:
    actions = actions_from_events(
        [event("fill", "f", "Field", value="4111", fp={"tag": "input", **field})], URL
    )
    assert actions[1].secret == "UI_PASSWORD"
    assert actions[1].value is None


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "explode"},
        {"type": "click"},  # missing target
        {"type": "fill", "target": {"name": "x", "candidates": []}},
        {"type": "click", "target": {"candidates": [{"strategy": "magic", "value": "x"}]}},
        {"type": "fill", "secret": "not an env var", "target": target("a", "A")},
    ],
)
def test_invalid_actions_are_rejected(bad: dict) -> None:
    with pytest.raises(ConfigurationError):
        Action.from_dict(bad)


@pytest.mark.parametrize("name", ["", "Upper", "1st", "a-b", "../x", "x" * 51])
def test_invalid_recording_names(name: str) -> None:
    with pytest.raises(ConfigurationError):
        Recording(name, URL)


def test_recording_json_round_trip_keeps_skill_fields() -> None:
    recording = Recording(
        "login", URL, actions=actions_from_events([event("click", "login", "Login")], URL)
    )
    data = recording.to_dict()

    assert data["actions"][1]["step"] == 2
    assert data["actions"][1]["locator"] == 'page.get_by_test_id("login")'
    assert data["actions"][1]["strategy"] == "testid"
    assert Recording.from_dict(json.loads(json.dumps(data))).to_dict()["actions"] == data["actions"]


def _sample() -> Recording:
    events = [
        event("fill", "username", "Username", value='quote " and \\ back', fp={"tag": "input"}),
        event("fill", "password", "Password", fp=PASSWORD_FP, secret=True),
        event("click", "login-button", "Login"),
        event("assert_visible", "title", "Products", url="https://shop.test/inventory.html"),
        event("click", "add", "Add to cart", url="https://shop.test/inventory.html"),
        {"action": "assert_url", "value": "https://shop.test/cart.html?session=***",
         "url": "https://shop.test/cart.html"},
    ]  # fmt: skip
    return Recording("checkout", URL, actions=actions_from_events(events, URL))


def test_generated_test_is_valid_and_secret_free() -> None:
    code = generate_test(_sample(), CodeOptions(comments=True, pretty=False))

    assert validate_python(code) is None
    assert 'page.get_by_test_id("username").fill("quote \\" and \\\\ back")' in code
    assert 'fill(os.environ["UI_PASSWORD"])' in code
    assert "expect(page).to_have_url(re.compile(" in code
    assert "def test_checkout(page: Page) -> None:" in code
    assert "# Step 3: Fill" in code


def test_pom_conversion_separates_locators_actions_assertions_and_data() -> None:
    result = convert_to_pom(_sample(), CodeOptions(pretty=False))
    files = {f.path: f.content for f in result.files}

    login = files["pages/generated/checkout/login_page.py"]
    inventory = files["pages/generated/checkout/inventory_page.py"]
    test = files["tests/ui/recorded/test_checkout.py"]
    data = json.loads(files["test_data/recorded/checkout.json"])

    assert "class LoginPage(BasePage):" in login
    assert 'self.username_input = page.get_by_test_id("username")' in login
    assert "def fill_username(self, value: str) -> None:" in login
    assert "expect(" not in login  # assertions stay in the test
    assert "expect(" not in inventory
    assert "expect(inventory_page.title_element)" in test
    assert 'login_page.fill_password(os.environ["UI_PASSWORD"])' in test
    assert data["username"] == 'quote " and \\ back'
    assert all(validate_python(c) is None for p, c in files.items() if p.endswith(".py"))


def test_unsupported_language_framework_combinations_are_refused() -> None:
    ensure_supported("python", "pytest")
    with pytest.raises(ValueError, match="not available"):
        ensure_supported("typescript", "jest")


def test_candidate_expressions() -> None:
    assert Candidate("role", "button", "Log in").describe() == (
        'page.get_by_role("button", name="Log in", exact=True)'
    )
    assert Candidate("xpath", "//a").describe() == 'page.locator("xpath=//a")'
