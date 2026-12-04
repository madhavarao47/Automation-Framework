"""Visual regression: stable screenshots, baselines and pixel comparison.

Comparison runs in a headless Chromium canvas (no image libraries needed) using a YIQ colour
distance per pixel, like pixelmatch. Baselines are keyed by name + browser + viewport so
renderings from different configurations are never compared.

CLI (used by the portal):
  python -m qa_framework.ui.visual capture --url U --out shot.png [--browser B] [--mask CSS]...
  python -m qa_framework.ui.visual compare --baseline a.png --actual b.png --diff d.png
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

from qa_framework.core.logger import get_logger

logger = get_logger(__name__)

BASELINE_DIR = "visual_baselines"
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")
DEFAULT_PIXEL_THRESHOLD = 0.1  # 0..1, per-pixel colour distance tolerance (anti-aliasing noise)
DEFAULT_MAX_DIFF_PERCENT = 0.1  # % of changed pixels allowed before the check fails

_COMPARE_JS = """
async ([baseline, actual, threshold]) => {
  const load = (src) => new Promise((ok, fail) => {
    const img = new Image(); img.onload = () => ok(img); img.onerror = () => fail(new Error("bad image")); img.src = src;
  });
  const [a, b] = await Promise.all([load(baseline), load(actual)]);
  const width = Math.max(a.width, b.width), height = Math.max(a.height, b.height);
  const pixels = (img) => {
    const c = document.createElement("canvas"); c.width = width; c.height = height;
    const ctx = c.getContext("2d"); ctx.drawImage(img, 0, 0);
    return ctx.getImageData(0, 0, width, height).data;
  };
  const pa = pixels(a), pb = pixels(b);
  const out = document.createElement("canvas"); out.width = width; out.height = height;
  const octx = out.getContext("2d"); const diff = octx.createImageData(width, height); const d = diff.data;
  const maxDelta = 35215 * threshold * threshold;
  const inBoth = (x, y) => x < a.width && y < a.height && x < b.width && y < b.height;
  let changed = 0, minX = width, minY = height, maxX = -1, maxY = -1;
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const i = (y * width + x) * 4;
    let differs;
    if (!inBoth(x, y)) differs = true;
    else {
      const blend = (p, k) => 255 + (p[k] - 255) * (p[i + 3] / 255);
      const r1 = blend(pa, i), g1 = blend(pa, i + 1), b1 = blend(pa, i + 2);
      const r2 = blend(pb, i), g2 = blend(pb, i + 1), b2 = blend(pb, i + 2);
      const yy = (r, g, bb) => r * 0.29889531 + g * 0.58662247 + bb * 0.11448223;
      const ii = (r, g, bb) => r * 0.59597799 - g * 0.2741761 - bb * 0.32180189;
      const qq = (r, g, bb) => r * 0.21147017 - g * 0.52261711 + bb * 0.31114694;
      const dy = yy(r1, g1, b1) - yy(r2, g2, b2), di = ii(r1, g1, b1) - ii(r2, g2, b2), dq = qq(r1, g1, b1) - qq(r2, g2, b2);
      differs = 0.5053 * dy * dy + 0.299 * di * di + 0.1957 * dq * dq > maxDelta;
    }
    if (differs) {
      changed++; d[i] = 230; d[i + 1] = 30; d[i + 2] = 50; d[i + 3] = 255;
      if (x < minX) minX = x; if (y < minY) minY = y; if (x > maxX) maxX = x; if (y > maxY) maxY = y;
    } else {
      const src = x < b.width && y < b.height ? pb : pa;
      const gray = 255 - (255 - (src[i] * 0.3 + src[i + 1] * 0.59 + src[i + 2] * 0.11)) * 0.25;
      d[i] = d[i + 1] = d[i + 2] = gray; d[i + 3] = 255;
    }
  }
  octx.putImageData(diff, 0, 0);
  return {
    changed, total: width * height, width, height,
    baseline_size: [a.width, a.height], actual_size: [b.width, b.height],
    bbox: maxX >= 0 ? [minX, minY, maxX - minX + 1, maxY - minY + 1] : null,
    diff_png: out.toDataURL("image/png").split(",", 2)[1],
  };
}
"""


@dataclass
class VisualResult:
    passed: bool
    changed_pixels: int
    total_pixels: int
    diff_percent: float
    max_diff_percent: float
    pixel_threshold: float
    size_mismatch: bool
    baseline_size: list[int]
    actual_size: list[int]
    changed_region: list[int] | None
    diff_path: str

    def message(self) -> str:
        size = (f" Size changed {self.baseline_size} -> {self.actual_size}."
                if self.size_mismatch else "")  # fmt: skip
        verdict = "within" if self.passed else "exceeds"
        return (
            f"{self.diff_percent:.3f}% of pixels changed ({self.changed_pixels}/{self.total_pixels}), "
            f"{verdict} the {self.max_diff_percent}% limit.{size}"
        )


def validate_name(name: str) -> str:
    if not NAME_PATTERN.fullmatch(name or ""):
        raise ValueError("Visual name: 1-80 chars of lowercase letters, digits, '_', '-', '.'")
    return name


def slug(text: str, fallback: str = "page") -> str:
    value = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:60]
    return value or fallback


def baseline_key(name: str, browser: str, width: int, height: int) -> str:
    return f"{validate_name(name)}--{browser}-{width}x{height}"


def _data_url(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def compare_on_page(
    page: Page,
    baseline: Path,
    actual: Path,
    diff_out: Path,
    pixel_threshold: float = DEFAULT_PIXEL_THRESHOLD,
    max_diff_percent: float = DEFAULT_MAX_DIFF_PERCENT,
) -> VisualResult:
    """Compare two PNGs using ``page`` (a blank page is fine) as the pixel engine."""
    if not 0 <= pixel_threshold <= 1:
        raise ValueError("pixel_threshold must be between 0 and 1")
    if not 0 <= max_diff_percent <= 100:
        raise ValueError("max_diff_percent must be between 0 and 100")
    page.set_content("<html><body></body></html>")
    raw = page.evaluate(_COMPARE_JS, [_data_url(baseline), _data_url(actual), pixel_threshold])
    diff_out.parent.mkdir(parents=True, exist_ok=True)
    diff_out.write_bytes(base64.b64decode(raw["diff_png"]))
    percent = round(raw["changed"] * 100 / raw["total"], 4) if raw["total"] else 0.0
    size_mismatch = raw["baseline_size"] != raw["actual_size"]
    return VisualResult(
        passed=not size_mismatch and percent <= max_diff_percent,
        changed_pixels=raw["changed"],
        total_pixels=raw["total"],
        diff_percent=percent,
        max_diff_percent=max_diff_percent,
        pixel_threshold=pixel_threshold,
        size_mismatch=size_mismatch,
        baseline_size=raw["baseline_size"],
        actual_size=raw["actual_size"],
        changed_region=raw["bbox"],
        diff_path=str(diff_out),
    )


def stable_screenshot(
    page: Page,
    path: Path,
    full_page: bool = True,
    mask: list[str] | None = None,
    element: Any = None,
) -> None:
    """Screenshot with fonts loaded, animations frozen, caret hidden and dynamic areas masked."""
    page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
    path.parent.mkdir(parents=True, exist_ok=True)
    masks = [page.locator(selector) for selector in (mask or [])]
    options: dict[str, Any] = {
        "path": str(path), "animations": "disabled", "caret": "hide",
        "mask": masks, "mask_color": "#FF00FF",
    }  # fmt: skip
    if element is not None:
        element.screenshot(**options)
    else:
        page.screenshot(full_page=full_page, **options)


def scratch_page(page: Page) -> Page:
    """A blank page for pixel comparison that never disturbs the page under test."""
    browser = page.context.browser
    # browser.new_page() contexts cannot open extra pages, so use a fresh one from the browser.
    return browser.new_page() if browser is not None else page.context.new_page()


def write_meta(png: Path, meta: dict[str, Any]) -> None:
    png.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def read_meta(png: Path) -> dict[str, Any]:
    meta_file = png.with_suffix(".json")
    if not meta_file.is_file():
        return {}
    try:
        return json.loads(meta_file.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- test helper
def expect_visual(
    page: Page,
    name: str,
    max_diff_percent: float = DEFAULT_MAX_DIFF_PERCENT,
    pixel_threshold: float = DEFAULT_PIXEL_THRESHOLD,
    mask: list[str] | None = None,
    full_page: bool = True,
) -> VisualResult | None:
    """Visual assertion for tests. The first run stores the baseline and returns None."""
    from qa_framework.core import evidence
    from qa_framework.core.config_manager import get_settings
    from qa_framework.core.settings import project_root

    ui = get_settings().ui
    viewport = page.viewport_size or {"width": ui.viewport_width, "height": ui.viewport_height}
    key = baseline_key(name, ui.browser, viewport["width"], viewport["height"])
    root = project_root()
    baseline = root / BASELINE_DIR / f"{key}.png"
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    actual = root / "reports" / "visual" / "actual" / f"{key}-{stamp}.png"
    stable_screenshot(page, actual, full_page=full_page, mask=mask)
    if not baseline.is_file():
        baseline.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(actual, baseline)
        write_meta(baseline, {"name": name, "browser": ui.browser, "viewport": viewport,
                              "created_at": now(), "source": "first test run", "mask": mask or []})  # fmt: skip
        return None
    compare_page = scratch_page(page)
    try:
        result = compare_on_page(
            compare_page, baseline, actual,
            root / "reports" / "visual" / "diffs" / f"{key}-{stamp}.png",
            pixel_threshold, max_diff_percent,
        )  # fmt: skip
    finally:
        compare_page.close()
    if not result.passed:
        try:
            evidence.attach_file(f"Visual diff: {name}", Path(result.diff_path))
        except Exception:
            logger.debug("Allure not active; diff saved at %s", result.diff_path)
        raise AssertionError(f"Visual check '{name}' failed: {result.message()}")
    return result


# --------------------------------------------------------------------------- CLI
def _cli_capture(args: argparse.Namespace) -> dict[str, Any]:
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch()
        page = browser.new_page(viewport={"width": args.width, "height": args.height})
        try:
            page.goto(args.url, wait_until="load", timeout=args.timeout)
            stable_screenshot(page, args.out, full_page=args.full_page, mask=args.mask)
            return {"ok": True, "url": page.url, "title": page.title()}
        finally:
            browser.close()


def _cli_compare(args: argparse.Namespace) -> dict[str, Any]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            result = compare_on_page(browser.new_page(), args.baseline, args.actual, args.diff,
                                     args.pixel_threshold, args.max_diff_percent)  # fmt: skip
            return {"ok": True, "result": asdict(result), "message": result.message()}
        finally:
            browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual regression helper")
    sub = parser.add_subparsers(dest="command", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("--url", required=True)
    cap.add_argument("--out", required=True, type=Path)
    cap.add_argument("--browser", default="chromium", choices=("chromium", "firefox", "webkit"))
    cap.add_argument("--width", type=int, default=1440)
    cap.add_argument("--height", type=int, default=900)
    cap.add_argument("--full-page", action="store_true")
    cap.add_argument("--mask", action="append", default=[])
    cap.add_argument("--timeout", type=int, default=30000)
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("--baseline", required=True, type=Path)
    cmp_.add_argument("--actual", required=True, type=Path)
    cmp_.add_argument("--diff", required=True, type=Path)
    cmp_.add_argument("--pixel-threshold", type=float, default=DEFAULT_PIXEL_THRESHOLD)
    cmp_.add_argument("--max-diff-percent", type=float, default=DEFAULT_MAX_DIFF_PERCENT)
    args = parser.parse_args()
    if args.command == "capture" and not args.url.startswith(("http://", "https://")):
        parser.error("--url must be http(s)")
    try:
        output = _cli_capture(args) if args.command == "capture" else _cli_compare(args)
    except Exception as exc:
        output = {"ok": False, "error": str(exc).splitlines()[0]}
    sys.stdout.write(json.dumps(output))
    raise SystemExit(0 if output.get("ok") else 1)


if __name__ == "__main__":
    main()
