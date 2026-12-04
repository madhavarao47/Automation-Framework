"""Visual regression workspace for one project: captures, baselines and comparisons.

Browser work runs in short-lived subprocesses (``python -m qa_framework.ui.visual``) so the
portal process never hosts Playwright itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qa_framework.core.exceptions import ConfigurationError
from qa_framework.core.settings import FRAMEWORK_ROOT, PROJECT_DIR_ENV, SUPPORTED_BROWSERS
from qa_framework.projects import Project
from qa_framework.ui.recorder import CAPTURE_REQUEST
from qa_framework.ui.visual import (
    BASELINE_DIR,
    baseline_key,
    now,
    read_meta,
    slug,
    validate_name,
    write_meta,
)

CAPTURE_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
BASELINE_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}--(chromium|firefox|webkit)-\d{2,5}x\d{2,5}$")
RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
SUBPROCESS_TIMEOUT = 120


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ConfigurationError(f"{path.name} is not a PNG image")
    return struct.unpack(">II", header[16:24])


class VisualStore:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.captures_dir = project.path / "reports" / "visual" / "captures"
        self.diffs_dir = project.path / "reports" / "visual" / "diffs"
        self.baselines_dir = project.path / BASELINE_DIR

    @property
    def viewport(self) -> tuple[int, int]:
        vp = self.project.config.get("ui", {}).get("viewport", {})
        return int(vp.get("width", 1440)), int(vp.get("height", 900))

    # ------------------------------------------------------------------ listing
    def _list(self, folder: Path, pattern: re.Pattern[str]) -> list[dict[str, Any]]:
        if not folder.is_dir():
            return []
        items = []
        for png in sorted(folder.glob("*.png"), reverse=True):
            if pattern.fullmatch(png.stem):
                items.append({"id": png.stem, **read_meta(png)})
        return items

    def listing(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "captures": self._list(self.captures_dir, CAPTURE_ID),
            "baselines": sorted(self._list(self.baselines_dir, BASELINE_ID), key=lambda b: b["id"]),
            "diffs": self._list(self.diffs_dir, CAPTURE_ID)[:30],
        }

    def file(self, kind: str, item_id: str) -> Path:
        folder, pattern = {
            "capture": (self.captures_dir, CAPTURE_ID),
            "baseline": (self.baselines_dir, BASELINE_ID),
            "diff": (self.diffs_dir, CAPTURE_ID),
        }.get(kind, (None, None))
        if folder is None or not pattern.fullmatch(item_id):
            raise ConfigurationError("Unknown image")
        path = folder / f"{item_id}.png"
        if not path.is_file():
            raise ConfigurationError("Image not found")
        return path

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _new_id() -> str:
        return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"

    def _run(self, args: list[str]) -> dict[str, Any]:
        env = {
            **os.environ,
            PROJECT_DIR_ENV: str(self.project.path),
            "PYTHONPATH": os.pathsep.join(
                p for p in (str(FRAMEWORK_ROOT), os.environ.get("PYTHONPATH", "")) if p
            ),
        }
        try:
            # Argument list only; every value is validated by the caller.
            completed = subprocess.run(  # noqa: S603
                [sys.executable, "-m", "qa_framework.ui.visual", *args],
                cwd=self.project.path, env=env, capture_output=True, text=True,
                timeout=SUBPROCESS_TIMEOUT, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired as exc:
            raise ConfigurationError("The browser did not finish in time") from exc
        try:
            output = json.loads(completed.stdout or "{}")
        except ValueError:
            output = {}
        if not output.get("ok"):
            detail = output.get("error") or (completed.stderr or "unknown error").strip()[-300:]
            raise ConfigurationError(f"Visual operation failed: {detail}")
        return output

    @staticmethod
    def _masks(mask: Any) -> list[str]:
        if isinstance(mask, str):
            mask = [m.strip() for m in mask.split(",")]
        masks = [str(m).strip() for m in (mask or []) if str(m).strip()]
        if len(masks) > 20 or any(len(m) > 200 for m in masks):
            raise ConfigurationError("At most 20 mask selectors of up to 200 characters")
        return masks

    # ------------------------------------------------------------------ capture
    def capture_url(
        self, url: str, name: str, browser: str, full_page: bool, mask: Any
    ) -> dict[str, Any]:
        if not re.match(r"^https?://\S+$", url or ""):
            raise ConfigurationError("URL must start with http:// or https://")
        if browser not in SUPPORTED_BROWSERS:
            raise ConfigurationError(f"Browser must be one of {SUPPORTED_BROWSERS}")
        masks = self._masks(mask)
        width, height = self.viewport
        capture_id = self._new_id()
        png = self.captures_dir / f"{capture_id}.png"
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        args = ["capture", "--url", url, "--out", str(png), "--browser", browser,
                "--width", str(width), "--height", str(height)]  # fmt: skip
        if full_page:
            args.append("--full-page")
        for selector in masks:
            args += ["--mask", selector]
        output = self._run(args)
        meta = {
            "name": slug(name or output.get("title", ""), "capture"), "url": output.get("url", url),
            "title": output.get("title", ""), "browser": browser,
            "viewport": {"width": width, "height": height}, "full_page": full_page,
            "mask": masks, "source": "manual capture", "created_at": now(),
        }  # fmt: skip
        write_meta(png, meta)
        return {"id": capture_id, **meta}

    def capture_recording(
        self, session_dir: Path, name: str, browser: str, full_page: bool, mask: Any
    ) -> dict[str, Any]:
        """Capture the page currently open in the managed recording browser."""
        masks = self._masks(mask)
        capture_id = self._new_id()
        (session_dir / CAPTURE_REQUEST).write_text(
            json.dumps({"id": capture_id, "full_page": full_page, "mask": masks}), encoding="utf-8"
        )
        result_file = session_dir / "captures" / f"{capture_id}.json"
        deadline = time.monotonic() + 15
        while not result_file.is_file():
            if time.monotonic() > deadline:
                (session_dir / CAPTURE_REQUEST).unlink(missing_ok=True)
                raise ConfigurationError("The recording browser did not respond to the capture")
            time.sleep(0.2)
        result = json.loads(result_file.read_text(encoding="utf-8"))
        if not result.get("ok"):
            raise ConfigurationError(f"Capture failed: {result.get('error')}")
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        png = self.captures_dir / f"{capture_id}.png"
        shutil.move(str(session_dir / "captures" / f"{capture_id}.png"), png)
        result_file.unlink(missing_ok=True)
        width, height = self.viewport
        meta = {
            "name": slug(name or result.get("title", ""), "capture"), "url": result.get("url", ""),
            "title": result.get("title", ""), "browser": browser,
            "viewport": {"width": width, "height": height}, "full_page": full_page,
            "mask": masks, "source": "recording browser", "created_at": now(),
        }  # fmt: skip
        write_meta(png, meta)
        return {"id": capture_id, **meta}

    # ------------------------------------------------------------------ sources
    def resolve_source(self, source: str, runs_dir: Path) -> tuple[Path, dict[str, Any]]:
        """``capture:<id>`` or ``run:<run_id>:<step>`` (a playback step screenshot)."""
        if source.startswith("capture:"):
            path = self.file("capture", source[8:])
            return path, read_meta(path)
        match = re.fullmatch(r"run:(\d{8}-\d{6}-[0-9a-f]{6}):(\d{1,4})", source)
        if not match:
            raise ConfigurationError("Source must be capture:<id> or run:<run_id>:<step>")
        run_dir = runs_dir / match.group(1)
        path = run_dir / "steps" / f"{int(match.group(2)):03d}.png"
        if not path.is_file():
            raise ConfigurationError("That playback step has no screenshot")
        run_meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        width, height = self.viewport
        return path, {
            "name": f"{run_meta.get('extra', {}).get('recording', 'run')}_step_{match.group(2)}",
            "browser": run_meta.get("extra", {}).get("browser", "chromium"),
            "viewport": {"width": width, "height": height}, "full_page": False,
            "source": f"playback {match.group(1)} step {match.group(2)}", "mask": [],
        }  # fmt: skip

    # ------------------------------------------------------------------ baselines
    def save_baseline(
        self, source: str, name: str, runs_dir: Path, recording: str = ""
    ) -> dict[str, Any]:
        path, meta = self.resolve_source(source, runs_dir)
        name = validate_name((name or meta.get("name") or "baseline").lower())
        vp = meta.get("viewport") or {}
        key = baseline_key(name, meta.get("browser", "chromium"), int(vp.get("width", 0)),
                           int(vp.get("height", 0)))  # fmt: skip
        self.baselines_dir.mkdir(parents=True, exist_ok=True)
        target = self.baselines_dir / f"{key}.png"
        shutil.copyfile(path, target)
        width, height = png_size(target)
        baseline = {
            "name": name, "browser": meta.get("browser"), "viewport": vp,
            "image_size": [width, height], "mask": meta.get("mask", []),
            "recording": recording, "url": meta.get("url", ""),
            "source": meta.get("source", source), "created_at": now(),
        }  # fmt: skip
        write_meta(target, baseline)
        return {"id": key, **baseline}

    def delete_baseline(self, key: str) -> None:
        path = self.file("baseline", key)
        path.unlink()
        path.with_suffix(".json").unlink(missing_ok=True)

    # ------------------------------------------------------------------ compare
    def compare(
        self, source: str, baseline: str, runs_dir: Path,
        pixel_threshold: float, max_diff_percent: float,
    ) -> dict[str, Any]:  # fmt: skip
        actual, actual_meta = self.resolve_source(source, runs_dir)
        base_path = self.file("baseline", baseline)
        base_meta = read_meta(base_path)
        if not 0 <= pixel_threshold <= 1 or not 0 <= max_diff_percent <= 100:
            raise ConfigurationError("pixel_threshold must be 0-1 and max_diff_percent 0-100")
        warnings = []
        base_browser, cur_browser = base_meta.get("browser"), actual_meta.get("browser")
        if base_browser and cur_browser and base_browser != cur_browser:
            warnings.append(f"Browser differs: baseline {base_browser}, current {cur_browser}")
        base_vp, cur_vp = base_meta.get("viewport"), actual_meta.get("viewport")
        if base_vp and cur_vp and base_vp != cur_vp:
            warnings.append("Viewport differs from the baseline")
        diff_id = self._new_id()
        self.diffs_dir.mkdir(parents=True, exist_ok=True)
        diff_png = self.diffs_dir / f"{diff_id}.png"
        output = self._run([
            "compare", "--baseline", str(base_path), "--actual", str(actual),
            "--diff", str(diff_png), "--pixel-threshold", str(pixel_threshold),
            "--max-diff-percent", str(max_diff_percent),
        ])  # fmt: skip
        result = {
            **output["result"], "message": output["message"], "warnings": warnings,
            "baseline": baseline, "source": source, "created_at": now(),
        }  # fmt: skip
        result.pop("diff_path", None)
        write_meta(diff_png, result)
        return {"id": diff_id, **result}

    def clear(self) -> int:
        """Delete captures and diffs (baselines are kept)."""
        removed = 0
        for folder in (self.captures_dir, self.diffs_dir):
            if folder.is_dir():
                for item in folder.iterdir():
                    if item.suffix in (".png", ".json"):
                        item.unlink()
                        removed += item.suffix == ".png"
        return removed
