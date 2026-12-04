"""Auto-healing tests against real pages whose DOM changed after recording."""

from __future__ import annotations

import functools
import json
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Page, sync_playwright

from portal.studio import RecordingStore
from qa_framework.core.config_manager import get_settings
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import PROJECT_DIR_ENV, HealingSettings
from qa_framework.projects import create_project
from qa_framework.ui.codegen import CodeOptions, convert_to_pom, generate_test, validate_python
from qa_framework.ui.executor import perform
from qa_framework.ui.healing import Healer, HealingError, healed
from qa_framework.ui.recorder import JS_DIR
from qa_framework.ui.recording import Action, Recording, Target

ORIGINAL = """<form><input data-testid="username" id="user-name" placeholder="Username">
<button data-testid="login-button" id="login-button" class="btn primary">Login</button>
<span data-testid="status">Ready</span></form>"""

PAGES = {
    "original.html": ORIGINAL,
    # Test id renamed; role + name still identify the button.
    "renamed.html": """<form><input data-testid="username" id="user-name" placeholder="Username">
<button data-testid="submit" id="submit" class="btn primary">Login</button>
<span data-testid="status">Ready</span></form>""",
    # Everything exact changed (test id, id, text, structure): only fuzzy similarity can find it.
    "redesigned.html": """<form><input data-testid="username" id="user-name" placeholder="Username">
<div class="actions"><a href="#">Help</a><button data-testid="login-btn" id="login-btn"
class="btn primary large">Log in</button><button class="btn">Cancel</button></div>
<span data-testid="state">Idle</span></form>""",
    "removed.html": """<form><input data-testid="username" placeholder="Username">
<p>Maintenance</p></form>""",
}


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("healing-site")
    for name, body in PAGES.items():
        (root / name).write_text(f"<!doctype html><html><body>{body}</body></html>", "utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="module")
def page(site: str) -> Iterator[Page]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        yield page
        browser.close()


def record_target(page: Page, site: str, selector: str) -> Target:
    page.goto(f"{site}/original.html")
    page.evaluate(f"() => {{ {(JS_DIR / 'candidates.js').read_text('utf-8')} }}")
    described = page.evaluate(
        "(sel) => window.__qa.describe(document.querySelector(sel), CFG)".replace(
            "CFG", "{testIdAttribute: 'data-testid'}"
        ),
        selector,
    )
    return Target.from_dict(described)


def healer(enabled: bool = True) -> Healer:
    return Healer(HealingSettings(enabled=enabled, primary_timeout_ms=500), "data-testid", 2000)


def test_primary_locator_needs_no_healing(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=login-button]")

    locator, event = healer().resolve(page, target)

    assert event is None
    assert locator.inner_text() == "Login"


def test_fallback_candidate_heals_renamed_test_id(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=login-button]")
    page.goto(f"{site}/renamed.html")

    locator, event = healer().resolve(page, target)

    assert event is not None
    assert event.strategy == "fallback"
    assert event.healed_with["strategy"] == "role"
    assert locator.get_attribute("data-testid") == "submit"


def test_fuzzy_match_heals_redesigned_element(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=login-button]")
    page.goto(f"{site}/redesigned.html")

    locator, event = healer().resolve(page, target)

    assert event is not None
    assert event.strategy == "fuzzy"
    assert event.score >= 0.6
    assert locator.get_attribute("data-testid") == "login-btn"
    assert event.new_candidates[0] == {"strategy": "testid", "value": "login-btn"}


def test_missing_element_fails_with_every_attempt_listed(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=login-button]")
    page.goto(f"{site}/removed.html")

    with pytest.raises(HealingError) as exc:
        healer().resolve(page, target)

    assert "get_by_test_id" in str(exc.value)
    assert "fuzzy match below threshold" in str(exc.value)


def test_assertions_cannot_pass_on_a_different_element(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=status]")
    page.goto(f"{site}/redesigned.html")
    action = Action("assert_text", target=target, value="Ready")

    # Exact fallbacks may resolve, but the assertion still checks the real value; fuzzy is off.
    with pytest.raises((HealingError, AssertionError)):
        perform(page, action, healer())

    only_text = Target(target.name, target.candidates[:1], target.fingerprint)
    with pytest.raises(HealingError, match="fuzzy matching disabled for assertions"):
        perform(page, Action("assert_text", target=only_text, value="Ready"), healer())


def test_healing_can_be_disabled(page: Page, site: str) -> None:
    target = record_target(page, site, "[data-testid=login-button]")
    page.goto(f"{site}/renamed.html")

    with pytest.raises(HealingError, match="auto-healing is off"):
        healer(enabled=False).resolve(page, target)


def test_generated_self_healing_code_heals_and_reports(
    page: Page, site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project("heal", site, site, tmp_path)
    monkeypatch.setenv(PROJECT_DIR_ENV, str(project.path))
    get_settings.cache_clear()
    target = record_target(page, site, "[data-testid=login-button]")
    recording = Recording("heal", f"{site}/original.html", actions=[
        Action("goto", url=f"{site}/original.html", value=f"{site}/original.html"),
        Action("click", target=target, url=f"{site}/original.html"),
    ])  # fmt: skip

    code = generate_test(recording, CodeOptions(healing=True, pretty=False))
    pom = convert_to_pom(recording, CodeOptions(healing=True, pretty=False))
    page.goto(f"{site}/renamed.html")
    healed(page, target.__dict__ | {"candidates": [c.__dict__ for c in target.candidates]}).click()
    get_settings.cache_clear()

    assert "healed(page, LOGIN_BUTTON).click()" in code
    assert validate_python(code) is None
    assert all(validate_python(f.content) is None for f in pom.files if f.path.endswith(".py"))
    assert any("return healed(self.page, self.LOGIN_BUTTON)" in f.content for f in pom.files)
    report = project.path / "reports" / "healing" / "healing.jsonl"
    assert json.loads(report.read_text().splitlines()[0])["strategy"] == "fallback"


def test_accepting_a_heal_promotes_the_locator(tmp_path: Path, page: Page, site: str) -> None:
    project = create_project("accept", site, site, tmp_path)
    store = RecordingStore(project)
    target = record_target(page, site, "[data-testid=login-button]")
    store.save(
        Recording("flow", f"{site}/original.html", actions=[
            Action("goto", url=f"{site}/original.html", value=f"{site}/original.html"),
            Action("click", target=target),
        ])
    )  # fmt: skip
    page.goto(f"{site}/redesigned.html")
    _, event = healer().resolve(page, target)

    updated = store.accept_heal("flow", 2, event.__dict__)

    primary = updated.actions[1].target.primary
    assert (primary.strategy, primary.value) == ("testid", "login-btn")
    assert "healed" in updated.actions[1].note
    with pytest.raises(ConfigurationError, match="changed since"):
        store.accept_heal("flow", 2, event.__dict__)
