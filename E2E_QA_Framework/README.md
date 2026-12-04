# Unified QA Automation Framework

One shared engine (`qa_framework/`) used by many projects (`projects/<name>/`), plus a local
web portal with four modules: **UI** (record & play with Playwright), **API**, **Database** and
**Mobile** (planned).

```
E2E_QA_Framework/
├── qa_framework/          shared engine (pip-installable)
│   ├── core/              config, logging, browser factory, API client, DB manager, evidence
│   ├── utilities/         assertions, data reader, retry
│   ├── ui/base_page.py    generic page object base
│   ├── pytest_plugin.py   options, markers, fixtures, failure evidence
│   ├── projects.py        project registry + scaffolding
│   └── templates/project/ skeleton for new projects
├── portal/                Flask app (localhost only)
├── projects/
│   └── saucedemo/         sample project (SauceDemo UI + DummyJSON API + PostgreSQL)
│       ├── config/        config.yaml + environments/{dev,qa,staging}.yaml
│       ├── pages/ api/ database/ test_data/
│       ├── tests/{unit,ui,api,database,integration,e2e}/
│       ├── recordings/    scripts recorded from the portal (Playwright codegen)
│       └── conftest.py    pytest_plugins = ["qa_framework.pytest_plugin"] + project fixtures
└── framework_tests/       engine + portal self-tests
```

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .                    # makes qa_framework importable from every project
python -m playwright install chromium firefox webkit
Copy-Item projects\saucedemo\.env.example projects\saucedemo\.env   # fill in credentials
```

## Portal

```powershell
run.bat                             # checks Python/venv/deps/Chromium, starts the portal, opens it
python -m portal                    # or start it directly: http://127.0.0.1:8080 (--port to change)
```

- **Home**: pick a project (or create one). Shows overall statistics (runs, pass rate, last run,
  14-day trend, recent failures) and one tile per module with its key numbers.
- Each module opens as its **own section** (no cross-module tabs; *⌂ Home* goes back). Tabs are
  grouped by the same workflow stages in every module: **Overview → Create → Run → Maintain →
  Configure**. Every page shows a one-line purpose and a *Next* link; each dashboard starts with
  a *Getting started* checklist that ticks itself off as you go.
  - **UI**: Dashboard · Record & Play Studio · Test Suites (page-object/E2E/recorded suites,
    native Codegen) · Run History (filter by type/status/name) · Healing Log · Visual Baselines
    · Environments.
  - **API**: Dashboard · API Studio · Test Suites · Run History · JSON Schemas · Environments.
  - **Database**: Dashboard · Test Suites · Run History · Connections. **Mobile**: Overview.
  - Dashboards are computed from the files the framework writes (runs, recordings,
    collections, schemas, baselines, heal logs): UI shows recordings, assertion density, pass
    rate, playback step pass/heal rate, locator quality, action and locator-strategy charts; API
    shows collections, endpoints, assertions, avg/p95 response time, methods, assertion types,
    status classes and the slowest endpoints. Secrets are never read.
- **UI Studio** (Playwright Automation Helper):
  1. *Configuration*: recording name, target URL, browser, environment, headless, Auto POM,
     comments, pretty format. Output: Python + Pytest (other languages shown as not available).
  2. *Start Recording* opens a managed browser with a floating **QA Recorder** toolbar
     (Record, Hover, Visible, Text, Value, Enabled, ARIA snapshot, Assert URL/Title). Actions
     appear live in the *Actions* table with ranked locators. *Stop Recording* saves
     `recordings/<name>.json`.
  3. Edit steps (reorder, duplicate, disable, delete, add actions/assertions, pick another
     locator), then *Save changes*. The *Review* panel flags weak locators, duplicates,
     hardcoded values and missing assertions.
  4. *Generate Code* writes `recordings/test_<name>.py`; *Convert to POM* writes page classes to
     `pages/generated/<name>/`, the test to `tests/ui/recorded/` and data to `test_data/recorded/`.
  5. *Playback* runs the steps in a real browser (Slow / Normal / Fast / Instant) with per-step
     status, screenshots (*Screenshots* tab), network log (*Network* tab) and a failure reason.
  6. *Run generated test* / *Run POM test* executes the generated files with pytest.
  7. *Export* / *Import* JSON recordings, *Download* a zip of the generated files, *Copy Code*.
  8. **Auto-healing**: if a primary locator breaks, playback tries the recorded alternatives,
     then a fuzzy fingerprint match (never for assertions). Healed steps show as *healed*;
     review them in the *Healing* tab and *Accept fix* to update the recording. Tick
     "Self-healing locators in generated code" to generate tests that heal too (heals are
     logged to `reports/healing/healing.jsonl`). Tune via `ui.healing` in `config/config.yaml`:
     `enabled`, `primary_timeout_ms` (5000), `fuzzy_threshold` (0.6), or set `HEALING=false`.
  9. **Visual regression** (*Screenshots* tab): *Capture* a URL (or the recording browser), mask
     dynamic areas with CSS selectors, *Save Baseline* (stored in `visual_baselines/`, keyed by
     name + browser + viewport), capture again and *Compare* to see the changed-pixel % and a red
     diff image. Add *Visual check* steps from the recorder toolbar; playback and generated tests
     (`expect_visual`) create the baseline on first run and compare afterwards.
  10. **Debugger** (*Debugger* tab): click the dot next to a step to set a breakpoint, then
     *Start debug*. The real browser pauses before step 1; use *Step*, *Continue* (runs to the
     next breakpoint), *Pause*, *Skip* and *Stop*. The panel shows the next step, URL, last
     error and the latest screenshot. A failed step stays current, so fix the page and *Step*
     retries it, or *Skip* past it.
  Native Playwright Codegen is still available under "Page-object suites & native Codegen".
  Status of every feature, deviations from Skill.md and limitations: see `PROGRESS.md`.
- **API Studio** (API tab), modelled on the reference REST Assured + TestNG project
  (`rest-assured-java-project`): build a collection of requests (method, path or URL, params,
  headers, JSON body, auth), add assertions (status one-of, response time, header, JSON value /
  exists / type / length, body text, JSON schema) and extract values (`{{token}}`, `{{id}}`) to
  chain into later requests. *Send* runs the selected request with the ones before it;
  *Run Collection* runs all of them with an HTML report. Build checks straight from a response
  (assert a path's current value, extract it, or save its JSON schema). Generate a PyTest file
  (`tests/api/generated/`) or download a Maven project with the reference layout (`pom.xml`,
  `testng.xml`, `BaseTest`, `ConfigReader`, `config-<env>.properties`, one ordered test per
  request with `dependsOnMethods` for chained steps, schemas). Secrets are only references:
  `${API_PASSWORD}` from `.env`, never stored values. Collections live in `api_collections/`;
  CLI: `python -m qa_framework.api.runner --collection api_collections/<n>.json --out <dir>`.
- **API / Database**: run a test file or a whole layer against a chosen environment.
- **Mobile**: placeholder; Appium integration is planned.
- **+ New project**: scaffolds `projects/<name>/` with config, environments, smoke tests for
  every layer, and an empty `recordings/` folder.

Each run is stored in `projects/<name>/reports/runs/<run_id>/` (`meta.json`, `output.log`,
`report.html`, `allure-results/`; playback adds `events.jsonl`, `network.jsonl`, `steps/`).
The portal binds to `127.0.0.1` only, accepts only same-origin POSTs, and only runs targets it
listed itself.

Studio recordings never store values typed into password-like fields: steps reference
`UI_PASSWORD`, read from the project's `.env` at runtime. Native Codegen scripts contain whatever
was typed, including passwords; replace secrets with
`os.environ[...]` or move the flow into a page-object test before committing.

## Running tests from the command line

Run from the project folder so reports land in that project:

```powershell
cd projects\saucedemo
pytest -m api -n auto                   # API tests in parallel
pytest -m ui --browser firefox          # UI tests (includes recordings/) on Firefox
pytest recordings --headed              # play all recordings with a visible browser
pytest -m ui --headed --env dev         # visible browser, dev environment
pytest -m "database or integration or e2e"   # needs PostgreSQL (see below)
```

From the framework root, `pytest` runs the engine and portal self-tests.

Markers are applied by folder: `unit`, `ui` (also `recordings/`), `api`, `database`,
`integration`, `e2e`, `mobile`; plus `smoke`, `regression`, `negative`.

Configuration precedence per project: `config/config.yaml` < `config/environments/<env>.yaml` <
environment variables / project `.env` < CLI options.

Database-dependent tests are **skipped** when the database is disabled for the environment
or `DB_USER` is not set, and **error** if it is configured but unreachable.

### Database (sample project)

```powershell
docker compose up -d postgres           # applies projects/saucedemo/database/schema.sql
```

Tests only delete rows they created, and only rows whose reference starts with `QA-`.

### Docker

```powershell
docker compose up --build --abort-on-container-exit --exit-code-from tests
docker compose run --rm tests -m api -n 4
```

The runner image is based on the official Playwright image and runs as the non-root `pwuser`.

## Reports and evidence

All paths are relative to the project folder.

| Artifact | Location |
|----------|----------|
| Allure results | `reports/allure-results` (`allure serve reports/allure-results`) |
| HTML report | `reports/html/report.html` |
| Logs | `logs/execution_<worker>.log` |
| Failure screenshots | `screenshots/` |
| Traces / videos | `reports/traces`, `reports/videos` (per `trace_mode` / `video_mode`) |

API request/response evidence is attached to Allure with credentials, tokens and auth headers
masked. Open a trace with `python -m playwright show-trace <file>.zip`.

## CI/CD

`.github/workflows/automation.yml` (at the repository root; jobs run inside `E2E_QA_Framework/`):
lint + engine self-tests -> API tests and UI tests
(Chromium/Firefox/WebKit matrix) -> database/integration/E2E tests against a PostgreSQL
service -> merged Allure report. Choose the project and environment via *Run workflow*
(default project: `saucedemo`).

Required repository secrets: `UI_USERNAME`, `UI_PASSWORD`, `API_USERNAME`, `API_PASSWORD`;
optional `CI_DB_PASSWORD`.

## Conventions

- Locators: prefer `get_by_role` / `get_by_test_id`; define each locator once in its page object.
- No `sleep`; rely on Playwright auto-waiting and `expect`.
- Test data lives in `test_data/`; `test_data/<area>/<env>/<file>.json` overrides the default file.
- Use `unique_reference()` for any data created by a test so parallel workers never collide.
- Secrets come only from environment variables; never commit `.env`.
