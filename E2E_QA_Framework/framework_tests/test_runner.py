"""Integration test for the portal runner: a real PyTest subprocess on a scaffolded project."""

from __future__ import annotations

import time
from pathlib import Path

from portal.runner import RunManager
from qa_framework.projects import create_project


def test_real_run_writes_log_meta_and_report(tmp_path: Path) -> None:
    project = create_project("demo", "https://demo.test", "https://demo.test", tmp_path)
    runs = RunManager()

    # Database is disabled in the template, so this suite skips without external systems.
    meta = runs.start_tests(project, "database", "DB suite", ["tests/database"], "qa")
    deadline = time.monotonic() + 120
    while (current := runs.get(project, meta.run_id)).status == "running":
        assert time.monotonic() < deadline, "run did not finish in time"
        time.sleep(0.2)

    log, _ = runs.read_log(project, meta.run_id)
    assert current.status == "passed", log
    assert current.exit_code == 0
    assert current.has_report
    assert "1 skipped" in log
    assert [r.run_id for r in runs.history(project, ("database",))] == [meta.run_id]
