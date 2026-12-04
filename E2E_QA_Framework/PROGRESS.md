# PROGRESS — Playwright Record & Play (UI Studio)

Tracks implementation against `D:\Playwright\Skill.md`. Only verified work is marked done.

Last verified: 2026-11-19 — 144 engine/portal tests pass; the priority SauceDemo workflow was run
end to end (record → save → generate → POM → playback → pytest of all generated tests), and
auto-healing, visual regression and the debugger were verified live on SauceDemo.
Cross-site check (record → playback → visual → healing → debugger → generated pytest) also
passed on the-internet.herokuapp.com (login; dropdown + checkboxes), demo.playwright.dev/todomvc,
practicetestautomation.com, demoqa.com and wikipedia.org. Fixes from that run: ambiguous
locators are ranked below unique ones and pinned with `.nth()` when nothing is unique; Enter in
a form no longer records the browser's implicit submit click; address-bar navigation while
recording becomes a `goto`; role names affected by CSS icon text are not used; `assert_count`
is never routed through single-element healing.

## Deviations from Skill.md (agreed: client laptop, no new global tooling)

| Skill.md | Implemented | Reason |
|---|---|---|
| React + Vite + TypeScript, Monaco | Flask + Jinja templates + vanilla JS (`portal/static/studio.js`), lightweight syntax highlighting | No Node/npm packages on the client laptop |
| FastAPI + Uvicorn + Swagger | Flask JSON API (`portal/studio_api.py`) | Reuses the existing portal; no extra server |
| WebSockets | 1 s polling of JSON endpoints | No extra dependencies; adequate for local use |
| SQLite | JSON files (`recordings/*.json`, `reports/runs/*/meta.json`) | Skill.md also lists JSON for action definitions; no relational data needed yet |
| Frontend :5173 / backend :8000 | Single portal at `http://127.0.0.1:8080` | One process, localhost only |

## Phase status

| Phase | Status | Notes |
|---|---|---|
| 1 Foundation | ✅ Done | Portal, workspace (Configuration / Actions / Workspace tabs) with light theme by default and a dark toggle, `run.bat` (checks Python, venv, deps, Chromium, starts portal, health-checks, opens browser; logs to `logs/`) |
| 2 Configuration | ✅ Done | Target URL (http/https validated, current browser URL shown while recording), browser, environment, headless, Auto POM, comments, pretty format. Language/framework: only **Python + Pytest** enabled; other combinations are shown disabled as "not available yet" |
| 3 Native Codegen | ✅ Done | "Launch Codegen" (python-pytest target) with process lifecycle, stop = full process-tree kill. Produces a script only (no action table), as Skill.md 5.2 requires |
| 4 Structured recording | ✅ Done | Injected recorder captures navigate, click, double-click, fill/type, press (Enter/Tab/Escape), check/uncheck, select, hover (toolbar mode), URL changes. Ranked locators (test id → role → label → placeholder → text → CSS), fingerprint, step/url/timestamp. Live action table + live code preview. Edit / delete / reorder / duplicate / disable / add manual action / add assertion; export & import JSON with validation |
| 5 Playback | ✅ Done | Real browser, sequential steps with auto-waiting, speeds Slow/Normal(500 ms)/Fast/Instant, per-step status, screenshots, totals/duration/current step/failure reason, categorized errors (locator not found, multiple matches, not visible, timeout, navigation, browser launch, assertion) |
| 6 Code generation | ✅ Done (Python) | Pytest code with highlighting, copy, download (zip), regenerate, syntax validation, "Run generated test". TypeScript/JavaScript **not implemented** |
| 7 POM conversion | ✅ Done | Page classes per URL path (locators + methods), test keeps assertions, data in `test_data/recorded/`, secrets via env vars; "Run POM test" |
| 8 Screenshots & network | ✅ Done | Automatic per-step screenshots + timeline; manual capture of any URL or of the page open in the recording browser; masks for dynamic areas, frozen animations, hidden caret, fonts awaited; baselines keyed by name + browser + viewport (`visual_baselines/`); pixel comparison (YIQ distance, configurable pixel tolerance and allowed %) with red diff image, changed region and browser/viewport warnings; Clear All keeps baselines; `assert_visual` step (toolbar "Visual check") in playback and generated code (`expect_visual`). Network viewer (method, status, type, duration, outcome, filter; no headers/cookies/bodies). Verified live on SauceDemo (identical page 0.000%, changed page 0.997% with the changed region located) and by `framework_tests/test_visual.py` |
| 9 Debugger | ✅ Done | `qa_framework/ui/debugger.py`: real Playwright session controlled over stdin. Step / Continue / Pause / Skip / Stop, breakpoints (toggled per step, remembered per recording), current-state panel (next step, URL, last error, screenshot, counts). A failed step stays current so *Step* retries it. Verified live on SauceDemo (step, continue to breakpoint at step 12 on `cart.html`, stop) and by `framework_tests/test_debugger.py` |
| 10 Validation & docs | 🟡 Partial | Tests: `framework_tests/test_recording.py`, `test_recorder_player.py` (real browser), `test_studio.py`, `test_review.py`, `test_healing.py`, `test_visual.py`, `test_debugger.py`. Review step (Skill.md 10.1) implemented. Remaining: user guide, security review write-up |

Beyond Skill.md phases, requested by the user:

| Feature | Status | Notes |
|---|---|---|
| Auto-healing locators | ✅ Done | `qa_framework/ui/healing.py`. Order: primary (auto-wait, `healing.primary_timeout_ms`) → recorded fallbacks that match exactly one element → fuzzy fingerprint match (weighted similarity of test id, id, text, label, name, placeholder, aria, href, classes; must reach `healing.fuzzy_threshold` and beat the runner-up). Fuzzy matching is never used for assertions; `assert_hidden` is never healed. Healed steps are reported as **healed** (not passed) in playback, with a Healing tab and *Accept fix* that promotes the healed locator in the recording. Optional self-healing generated code (`healed(page, TARGET)`, POM properties) logs heals to `reports/healing/healing.jsonl` and Allure. Toggles: "Auto-healing during playback", "Self-healing locators in generated code", config `ui.healing.*`, env `HEALING=false`. Verified live on SauceDemo with 3 broken locators (healed, accepted; fails clearly with healing off) and by `framework_tests/test_healing.py` |

## Portal sections and dashboards

| Feature | Status | Notes |
|---|---|---|
| Self-contained module sections | ✅ Done | `portal/app.py` `MODULE_PAGES`; section nav with *Home* and only that module's tabs |
| Dashboards | ✅ Done | `portal/stats.py`: home (all modules), UI, API, Database KPIs, gauges, 14-day trend, distributions, slowest endpoints, recent failures |
| Extra tabs | ✅ Done | UI: Test Suites, Run History, Healing Log, Visual Baselines, Environments. API: Test Suites, Run History, JSON Schemas, Environments. Database: Connections |

## API Studio (from the reference `rest-assured-java-project`)

| Feature | Status | Notes |
|---|---|---|
| Collections | ✅ Done | `qa_framework/api/collection.py`; JSON in `projects/<p>/api_collections/`. Requests, auth (none/bearer/basic/API key, collection default + per-request), variables, `{{var}}` chaining, `${ENV}` secrets; literal secrets are rejected on save |
| Assertions | ✅ Done | status one-of (reference `anyOf(is(200), is(201))`), response time (`time(lessThan(2000L))`), header contains, JSON equals/exists/type/length, body contains, JSON schema |
| Runner | ✅ Done | `qa_framework/api/runner.py`: events + HTML report, secrets masked (password/token never in output). Portal *Send* (requests 1..N in a subprocess) and *Run Collection* (background run) |
| PyTest generation | ✅ Done | `tests/api/generated/test_<n>.py` using `api_client`, shared assertions and Allure steps |
| REST Assured export | ✅ Done (not compiled here) | Maven zip with the reference layout plus request spec, chaining (`VARS`, `dependsOnMethods`), auth, JSON-path/schema matchers, per-env properties. No JDK/Maven on this laptop, so the Java output is verified by content tests only |
| Samples | ✅ Done | `get_user_by_id` (direct port of the reference test) and `dummyjson_products_crud` (login → me → list → get → create → update → delete), both passing live |

Fix found while building it: the shared `api_client` fixture kept cookies between tests
(DummyJSON's login sets an auth cookie), which made `test_current_user_requires_token` pass
authentication; the fixture is now per test.

## Assertions (Skill.md 7)

Toolbar in the recorded browser: Visible, Text, Value, Enabled, ARIA snapshot, URL, Title.
Editor: also Hidden and Count. Assertions are only added explicitly by the tester.

## Security (Skill.md 15)

- Password-like fields (type=password or names like password/token/otp/pin/card) are never
  stored; the step references `UI_PASSWORD` and the value is read from `.env` at runtime.
- Element fingerprints never include field contents; URLs have sensitive query values masked.
- Network log stores no headers, cookies or bodies.
- Portal binds to 127.0.0.1, rejects cross-origin POSTs, accepts only listed run targets, and
  writes generated code only below `recordings/`, `pages/generated/`, `tests/ui/recorded/`,
  `test_data/recorded/`.

## Known limitations

- Recording covers the main frame; iframes and popup windows are not replayed.
- Scroll is not recorded (Playwright scrolls automatically before actions).
- URL changes after the first navigation are kept as **disabled** `wait_for_url` steps.
- A recording session is one per project at a time.
- Visual checks on live content sites (rotating banners, ads) need masks for those areas.
- Identical elements with no distinguishing attributes (e.g. unlabeled checkboxes) cannot be
  healed if their only locator breaks; healing refuses to guess.
- After a portal restart, runs that were in progress show as `interrupted`.
