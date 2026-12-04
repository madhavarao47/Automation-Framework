"""Auto-healing locator resolution.

Order: primary locator (normal auto-wait) -> recorded fallback candidates that match exactly one
element -> fuzzy fingerprint match (actions only, never assertions). Every heal is reported so a
tester can review and accept it; healing never turns a missing element into a silent pass.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from qa_framework.core.logger import get_logger
from qa_framework.core.settings import HealingSettings
from qa_framework.ui.recording import Candidate, Target, to_locator

logger = get_logger(__name__)
_CANDIDATES_JS = (Path(__file__).resolve().parent / "js" / "candidates.js").read_text("utf-8")
_MIN_MARGIN = 0.05  # best fuzzy match must beat the runner-up by this much


class HealingError(Exception):
    """No candidate located the element; ``attempts`` explains what was tried."""

    def __init__(self, target: Target, attempts: list[str]) -> None:
        super().__init__(f"Element '{target.name}' not found. Tried: " + "; ".join(attempts))
        self.attempts = attempts


@dataclass
class HealEvent:
    target: str
    original: dict[str, Any]
    healed_with: dict[str, Any]
    strategy: str  # fallback | fuzzy
    score: float | None = None
    new_candidates: list[dict[str, Any]] = field(default_factory=list)
    fingerprint: dict[str, Any] = field(default_factory=dict)
    url: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    def message(self) -> str:
        if self.strategy == "fallback":
            how = f"fallback locator {self.healed_with.get('expression')}"
        else:
            how = f"fuzzy match (score {self.score})"
        return f"Healed '{self.target}': {self.original.get('expression')} failed, used {how}"


def _describe(candidate: Candidate) -> dict[str, Any]:
    return {**asdict(candidate), "expression": candidate.describe()}


class Healer:
    def __init__(
        self,
        settings: HealingSettings,
        test_id_attribute: str = "data-testid",
        default_timeout_ms: int = 10000,
    ) -> None:
        self.settings = settings
        self._config = {"testIdAttribute": test_id_attribute}
        self._default_timeout_ms = default_timeout_ms

    def resolve(
        self, page: Page, target: Target, allow_fuzzy: bool = True
    ) -> tuple[Locator, HealEvent | None]:
        primary = target.primary
        locator = to_locator(page, primary)
        timeout = (min(self.settings.primary_timeout_ms, self._default_timeout_ms)
                   if self.settings.enabled else self._default_timeout_ms)  # fmt: skip
        try:
            locator.wait_for(state="attached", timeout=timeout)
            return locator, None
        except PlaywrightError as exc:
            reason = str(exc).splitlines()[0]
            if not self.settings.enabled:
                raise HealingError(
                    target, [f"{primary.describe()} ({_short(reason)})", "auto-healing is off"]
                ) from exc
        attempts = [f"{primary.describe()} ({_short(reason)})"]

        for candidate in target.candidates[1:]:
            fallback = to_locator(page, candidate)
            try:
                count = fallback.count()
            except PlaywrightError as exc:
                attempts.append(f"{candidate.describe()} (invalid: {_short(str(exc))})")
                continue
            if count == 1:
                return fallback, self._event(page, target, candidate, "fallback")
            attempts.append(f"{candidate.describe()} ({count} matches)")

        if allow_fuzzy and target.fingerprint.get("tag"):
            best = self._fuzzy(page, target.fingerprint)
            if (
                best
                and best["score"] >= self.settings.fuzzy_threshold
                and best["margin"] >= _MIN_MARGIN
            ):
                new_candidates = [c for c in best["described"]["candidates"] if c.get("value")]
                event = HealEvent(
                    target=target.name,
                    original=_describe(primary),
                    healed_with={
                        "expression": best["described"]["name"],
                        "selector": best["selector"],
                    },
                    strategy="fuzzy",
                    score=best["score"],
                    new_candidates=new_candidates,
                    fingerprint=best["described"].get("fingerprint", {}),
                    url=page.url,
                )
                logger.warning(event.message())
                return page.locator(best["selector"]), event
            score = f"best score {best['score']}, margin {best['margin']}" if best else "no element"
            attempts.append(
                f"fuzzy match below threshold {self.settings.fuzzy_threshold} ({score})"
            )
        elif not allow_fuzzy:
            attempts.append("fuzzy matching disabled for assertions")
        raise HealingError(target, attempts)

    def _fuzzy(self, page: Page, fingerprint: dict[str, Any]) -> dict[str, Any] | None:
        try:
            page.evaluate(f"() => {{ {_CANDIDATES_JS} }}")
            return page.evaluate(
                "([fp, cfg]) => window.__qa.findBest(fp, cfg)", [fingerprint, self._config]
            )
        except PlaywrightError as exc:
            logger.warning("Fuzzy healing unavailable: %s", _short(str(exc)))
            return None

    def _event(self, page: Page, target: Target, used: Candidate, strategy: str) -> HealEvent:
        event = HealEvent(
            target=target.name,
            original=_describe(target.primary),
            healed_with=_describe(used),
            strategy=strategy,
            url=page.url,
        )
        logger.warning(event.message())
        return event


def _short(text: str, limit: int = 140) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- generated tests
_REPORT_FILE = Path("reports") / "healing" / "healing.jsonl"


def healed(page: Page, target: dict[str, Any] | Target, assertion: bool = False) -> Locator:
    """Self-healing locator for generated tests: ``healed(page, LOGIN_BUTTON).click()``.

    Heals are appended to ``reports/healing/healing.jsonl`` and attached to the Allure report.
    """
    from qa_framework.core import evidence
    from qa_framework.core.config_manager import get_settings
    from qa_framework.core.settings import project_root

    resolved = target if isinstance(target, Target) else Target.from_dict(target)
    ui = get_settings().ui
    healer = Healer(ui.healing, ui.test_id_attribute, ui.default_timeout_ms)
    locator, event = healer.resolve(page, resolved, allow_fuzzy=not assertion)
    if event is not None:
        report = project_root() / _REPORT_FILE
        report.parent.mkdir(parents=True, exist_ok=True)
        with report.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(event)) + "\n")
        try:
            evidence.attach_json(f"Self-healed: {resolved.name}", asdict(event))
        except Exception:
            logger.debug("Allure not active; heal recorded in %s", report)
    return locator
