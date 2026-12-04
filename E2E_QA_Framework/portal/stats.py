"""Statistics for the portal dashboards, computed from files the framework already writes.

Sources: ``reports/runs/*/meta.json`` + ``events.jsonl`` (runs), ``recordings/*.json``,
``api_collections/*.json``, ``api/schemas``, ``visual_baselines``, ``reports/healing``.
Nothing here reads ``.env`` or secret values.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

import yaml

from portal.runner import RunManager, RunMeta
from portal.studio import read_jsonl
from qa_framework.api.collection import COLLECTIONS_DIR, SCHEMAS_DIR, ApiCollection
from qa_framework.core.exceptions import ConfigurationError
from qa_framework.projects import Project
from qa_framework.ui.recording import ASSERTIONS, load_recording

UI_KINDS = ("record", "playback", "debug", "ui")
MODULE_KINDS = {"ui": UI_KINDS, "api": ("api",), "database": ("database",), "mobile": ("mobile",)}
DAYS = 14


def parse_time(ts: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


def _pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))], 1)


def run_stats(runs: list[RunMeta]) -> dict[str, Any]:
    """Totals, pass rate, durations and a per-day trend for the last DAYS days."""
    finished = [r for r in runs if r.status not in ("running",)]
    graded = [r for r in finished if r.status in ("passed", "failed", "finished")]
    passed = sum(r.status in ("passed", "finished") for r in graded)
    durations = []
    for r in finished:
        start, end = parse_time(r.started_at), parse_time(r.finished_at)
        if start and end:
            durations.append((end - start).total_seconds())
    today = datetime.now(UTC).date()
    days = [today - timedelta(days=i) for i in range(DAYS - 1, -1, -1)]
    trend = {d: {"passed": 0, "failed": 0, "other": 0} for d in days}
    for r in runs:
        start = parse_time(r.started_at)
        if start and start.date() in trend:
            bucket = "passed" if r.status in ("passed", "finished") else (
                "failed" if r.status == "failed" else "other")  # fmt: skip
            trend[start.date()][bucket] += 1
    peak = max((sum(v.values()) for v in trend.values()), default=0) or 1
    return {
        "total": len(runs),
        "passed": passed,
        "failed": sum(r.status == "failed" for r in graded),
        "running": sum(r.status == "running" for r in runs),
        "pass_rate": _pct(passed, len(graded)),
        "avg_duration_s": round(mean(durations), 1) if durations else None,
        "last": runs[0] if runs else None,
        "trend": [
            {
                "day": d.strftime("%d %b"),
                **v,
                "total": sum(v.values()),
                "height": round(100 * sum(v.values()) / peak),
            }
            for d, v in trend.items()
        ],  # fmt: skip
        "recent_failures": [r for r in runs if r.status == "failed"][:5],
    }


def distribution(counter: Counter[str], limit: int = 8) -> list[dict[str, Any]]:
    total = sum(counter.values()) or 1
    return [
        {"label": k, "count": v, "pct": round(100 * v / total)}
        for k, v in counter.most_common(limit)
    ]


def _history(runs: RunManager, project: Project, kinds: tuple[str, ...]) -> list[RunMeta]:
    return runs.history(project, kinds, limit=500)


# --------------------------------------------------------------------------- UI
def ui_stats(runs: RunManager, project: Project) -> dict[str, Any]:
    recordings, actions, assertions = [], Counter(), 0
    strategies: Counter[str] = Counter()
    for path in sorted(project.recordings_dir.glob("*.json")):
        try:
            rec = load_recording(path)
        except (ConfigurationError, json.JSONDecodeError, KeyError):
            continue
        recordings.append(rec)
        for action in rec.actions:
            actions[action.type] += 1
            assertions += action.type in ASSERTIONS
            if action.target:
                strategies[
                    action.target.primary.strategy
                    + (" (nth)" if action.target.primary.nth is not None else "")
                ] += 1
    strong = sum(
        v for k, v in strategies.items() if k in ("testid", "role", "label", "placeholder")
    )

    history = _history(runs, project, UI_KINDS)
    playbacks = [r for r in history if r.kind == "playback"]
    steps = Counter()
    for r in playbacks[:100]:
        for event in read_jsonl(runs.run_dir(project, r.run_id) / "events.jsonl"):
            if event.get("event") == "summary":
                for key in ("passed", "healed", "failed", "skipped"):
                    steps[key] += int(event.get(key) or 0)
    heal_log = project.path / "reports" / "healing" / "healing.jsonl"
    baselines = list((project.path / "visual_baselines").glob("*.png"))
    files = {layer: len(project.test_files(layer)) for layer in ("ui", "e2e")}
    executed = steps["passed"] + steps["healed"] + steps["failed"]
    return {
        "recordings": len(recordings),
        "actions": sum(actions.values()),
        "assertions": assertions,
        "assertion_density": _pct(assertions, sum(actions.values())),
        "generated_tests": sum(
            (project.recordings_dir / f"test_{r.name}.py").is_file() for r in recordings
        ),
        "pom_tests": sum(
            (project.path / "tests/ui/recorded" / f"test_{r.name}.py").is_file() for r in recordings
        ),
        "suite_files": files,
        "codegen_scripts": len(project.recordings()),
        "baselines": len(baselines),
        "heals_logged": len(read_jsonl(heal_log)) if heal_log.is_file() else 0,
        "steps": dict(steps),
        "step_pass_rate": _pct(steps["passed"] + steps["healed"], executed),
        "heal_rate": _pct(steps["healed"], executed),
        "locator_quality": _pct(strong, sum(strategies.values())),
        "action_types": distribution(actions),
        "strategies": distribution(strategies),
        "runs": run_stats(history),
        "playback_runs": run_stats(playbacks),
        "suite_runs": run_stats([r for r in history if r.kind == "ui"]),
    }


# --------------------------------------------------------------------------- API
def _collections(project: Project) -> list[ApiCollection]:
    out = []
    for path in sorted((project.path / COLLECTIONS_DIR).glob("*.json")):
        try:
            out.append(ApiCollection.from_dict(json.loads(path.read_text(encoding="utf-8"))))
        except (ConfigurationError, json.JSONDecodeError):
            continue
    return out


def api_stats(runs: RunManager, project: Project) -> dict[str, Any]:
    collections = _collections(project)
    methods, checks, endpoints = Counter(), Counter(), set()
    requests = chained = 0
    for c in collections:
        for r in c.requests:
            requests += 1
            methods[r.method] += 1
            endpoints.add((r.method, r.path))
            chained += len(r.extract)
            for a in r.assertions:
                checks[a.type] += 1
    history = _history(runs, project, ("api",))
    collection_runs = [r for r in history if r.extra.get("collection")]
    times: list[float] = []
    statuses: Counter[str] = Counter()
    per_endpoint: dict[str, list[float]] = {}
    assertions_total = assertions_passed = 0
    for r in collection_runs[:100]:
        for e in read_jsonl(runs.run_dir(project, r.run_id) / "events.jsonl"):
            if e.get("event") != "request" or not e.get("response"):
                continue
            elapsed = float(e["response"]["elapsed_ms"])
            times.append(elapsed)
            statuses[f"{str(e['response']['status'])[0]}xx"] += 1
            per_endpoint.setdefault(f"{e['method']} {e['path']}", []).append(elapsed)
            for a in e.get("assertions", []):
                assertions_total += 1
                assertions_passed += bool(a.get("passed"))
    slowest = sorted(
        (
            {"endpoint": k, "avg_ms": round(mean(v)), "calls": len(v)}
            for k, v in per_endpoint.items()
        ),
        key=lambda x: -x["avg_ms"],
    )[:6]
    generated = project.path / "tests" / "api" / "generated"
    api_files = project.test_files("api")
    return {
        "collections": len(collections),
        "requests": requests,
        "endpoints": len(endpoints),
        "assertions": sum(checks.values()),
        "chained": chained,
        "schemas": len(list((project.path / SCHEMAS_DIR).glob("*.json"))),
        "suite_files": len([f for f in api_files if "/generated/" not in f]),
        "generated_files": len(list(generated.glob("test_*.py"))) if generated.is_dir() else 0,
        "methods": distribution(methods),
        "checks": distribution(checks, limit=9),
        "statuses": distribution(statuses),
        "avg_ms": round(mean(times)) if times else None,
        "p95_ms": _percentile(times, 0.95),
        "assertion_pass_rate": _pct(assertions_passed, assertions_total),
        "slowest": slowest,
        "runs": run_stats(history),
        "collection_runs": run_stats(collection_runs),
        "suite_runs": run_stats([r for r in history if not r.extra.get("collection")]),
    }


# --------------------------------------------------------------------------- database / envs
def environments(project: Project) -> list[dict[str, Any]]:
    """Effective non-secret settings per environment (raw YAML, no .env)."""
    base = project.config
    rows = []
    for env in project.environments:
        path = project.path / "config" / "environments" / f"{env}.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

        def pick(section: str, key: str, default: Any = None, data: dict = data) -> Any:
            value = (data.get(section) or {}).get(key)
            return value if value is not None else (base.get(section) or {}).get(key, default)

        rows.append({
            "name": env,
            "ui_base_url": pick("ui", "base_url"), "browser": pick("ui", "browser"),
            "headless": pick("ui", "headless"), "trace": pick("ui", "trace_mode"),
            "api_base_url": pick("api", "base_url"), "max_ms": pick("api", "max_response_time_ms"),
            "timeout_s": pick("api", "timeout_seconds"),
            "db_enabled": pick("database", "enabled"), "db_host": pick("database", "host"),
            "db_name": pick("database", "name"), "db_dialect": pick("database", "dialect"),
            "db_port": pick("database", "port"),
        })  # fmt: skip
    return rows


def database_stats(runs: RunManager, project: Project) -> dict[str, Any]:
    history = _history(runs, project, ("database",))
    files = {layer: len(project.test_files(layer)) for layer in ("database", "integration")}
    return {"suite_files": files, "runs": run_stats(history), "environments": environments(project)}


def home_stats(runs: RunManager, project: Project) -> dict[str, Any]:
    ui, api, db = ui_stats(runs, project), api_stats(runs, project), database_stats(runs, project)
    everything = _history(runs, project, tuple(k for kinds in MODULE_KINDS.values() for k in kinds))
    return {"ui": ui, "api": api, "database": db, "all": run_stats(everything)}


def heal_log(runs: RunManager, project: Project) -> list[dict[str, Any]]:
    """Heals from playback runs and from self-healing generated tests, newest first."""
    rows = []
    for r in runs.history(project, ("playback",), limit=60):
        for e in read_jsonl(runs.run_dir(project, r.run_id) / "events.jsonl"):
            if e.get("event") == "healed":
                source = f"Playback {r.extra.get('recording', '')}"
                rows.append({"source": source, "run_id": r.run_id,
                             "step": e.get("step"), **(e.get("heal") or {})})  # fmt: skip
    log = project.path / "reports" / "healing" / "healing.jsonl"
    for e in read_jsonl(log) if log.is_file() else []:
        rows.append({"source": "Generated test", "run_id": None, "step": None, **e})
    rows.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)
    return rows[:300]


def schema_summaries(project: Project) -> list[dict[str, Any]]:
    folder: Path = project.path / SCHEMAS_DIR
    used: Counter[str] = Counter(
        a.value
        for c in _collections(project)
        for r in c.requests
        for a in r.assertions
        if a.type == "schema"
    )
    out = []
    for path in sorted(folder.glob("*.json")):
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            schema = {}
        out.append({
            "name": path.stem, "type": schema.get("type", "?"),
            "properties": len(schema.get("properties") or {}),
            "required": len(schema.get("required") or []), "used_by": used[path.stem],
            "content": json.dumps(schema, indent=2),
        })  # fmt: skip
    return out
