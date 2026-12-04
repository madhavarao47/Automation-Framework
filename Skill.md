# SKILL.md — Playwright Record & Play Automation Helper

## 1. Project Objective

Build a professional Playwright Automation Helper for QA engineers.

The application must allow testers to record real browser interactions, generate Playwright automation scripts, replay recorded tests, inspect locators, debug failures, and convert recorded scripts into a maintainable Page Object Model (POM) framework.

The application should behave like a practical QA automation engineering tool, not just a browser recorder.

### Main capabilities

1. Browser-based recording.
2. Real-time action capture.
3. Playwright code generation.
4. Recorded test playback.
5. Smart locator generation.
6. Assertion generation and management.
7. Page Object Model conversion.
8. Screenshot capture and visual regression.
9. Network activity inspection.
10. Step-by-step debugging.
11. Recording import and export.
12. Downloadable automation projects.

## 2. Technology Stack

### Frontend
- React
- Vite
- TypeScript
- HTML5
- CSS3
- Monaco Editor
- WebSockets for live updates

### Backend
- Python
- FastAPI
- Uvicorn
- Pydantic
- SQLAlchemy

### Automation
- Playwright Python
- Playwright Codegen
- Pytest
- Playwright Inspector
- Allure Reports

### Storage
- SQLite initially
- JSON for recorded action definitions
- Local folders for scripts, screenshots, logs, and reports

### Environment
- Windows 10/11
- VS Code
- Python
- Node.js and npm

Python is the primary implementation language for the application. The code generator may support additional Playwright output languages where implemented and verified.

---

## 3. Application Startup

Create a `run.bat` file.

When executed:

1. Check Python and Node.js installations.
2. Create the Python virtual environment if required.
3. Install backend dependencies.
4. Install frontend dependencies.
5. Verify Playwright browser installation.
6. Initialize the local database.
7. Start FastAPI.
8. Start React/Vite.
9. Check service health.
10. Open the application automatically.

Local URLs:

- Frontend: `http://localhost:5173`
- Backend: `http://localhost:8000`
- Swagger: `http://localhost:8000/docs`

The application must provide clear startup errors and write logs to the logs folder.

---

# 4. Main Workspace Design

Follow the uploaded Playwright Automation Helper screenshots.

Use a professional dark navy interface with blue primary actions.

The main workspace must contain:

1. Configuration panel.
2. Actions panel.
3. Generated Code workspace.

The UI must be responsive and easy to use during actual QA activities.

## 4.1 Configuration Panel

### Target URL
- Accept the application URL.
- Validate the URL.
- Support HTTP and HTTPS.
- Display the current browser URL during recording.

### Output Language

Options:
- Python
- TypeScript
- JavaScript

### Browser

Options:
- Chromium
- Firefox
- WebKit

### Test Framework

Options:
- Pytest
- Playwright Test
- Jest
- Mocha

Only enable combinations supported by the code generator. Do not generate incompatible framework code.

### Additional Options

- Run in Headless Mode
- Auto-generate POM
- Add Code Comments
- Pretty Format Code

Retain the selected configuration for the current recording.

---

# 5. Playwright Record & Play Engine

## 5.1 Recording Concept

The tool must allow QA engineers to interact with a real browser while automation actions are captured.

The recording workflow:

1. Tester enters a target URL.
2. Tester selects browser and output language.
3. Tester clicks Start Recording.
4. Application launches a managed browser.
5. Tester interacts with the application.
6. Actions are captured.
7. Generated code is updated.
8. Tester stops recording.
9. Recording is saved.
10. Tester reviews and replays the test.

The recorder should help testers explore application workflows, discover stable selectors, and create initial automation scripts.

## 5.2 Use Native Playwright Codegen

Use Playwright's native Codegen capability as a supported recording option.

For Python:

```bash
playwright codegen https://www.saucedemo.com/ --target=python
```

For TypeScript:

```bash
playwright codegen https://www.saucedemo.com/ --target=playwright-test
```

The backend must manage the Codegen process, including:

- Starting the process.
- Passing the target URL.
- Selecting the browser.
- Selecting the output target.
- Managing the generated output file.
- Detecting process termination.
- Handling errors.
- Cleaning up processes when recording stops.

Native Codegen launches a browser and Playwright Inspector. It is not automatically an embedded component inside the React application.

Do not claim that the application receives a structured action stream directly from Codegen unless a real integration has been implemented.

For an editable action table, implement a separate structured recording layer that captures supported browser interactions and stores them as JSON.

Both recording modes should produce compatible test definitions where possible.

## 5.3 Capture Supported Actions

Capture:

- Page navigation
- Click
- Double-click
- Fill
- Type
- Press
- Check
- Uncheck
- Select option
- Hover
- Scroll
- Keyboard interactions
- Form interactions
- URL changes

For each action, store:

- Step number
- Action type
- Locator
- Locator strategy
- Input value where safe
- Page URL
- Timestamp
- Execution status

Capture actions in real time and display them in the frontend.

## 5.4 Locator Generation

Prefer stable locator strategies.

Recommended priority:

1. Test IDs
2. Role-based locators
3. Label-based locators
4. Placeholder-based locators
5. Text-based locators
6. CSS selectors
7. XPath as a last resort

Example:

```python
page.get_by_role("button", name="Login").click()
```

Prefer this over fragile absolute XPath expressions.

The application must allow users to inspect and edit generated locators.

Include a locator inspection feature that displays:

- Locator type
- Locator expression
- Matching element count
- Element visibility
- Suggested alternative locator

Avoid selecting elements using unstable generated IDs, index positions, or deeply nested DOM paths unless necessary.

## 5.5 Recording Controls

Implement:

| Control | Expected behavior |
|---|---|
| Start Recording | Launch browser and begin recording |
| Stop Recording | Stop recording and save captured actions |
| Playback | Replay recorded actions |
| Generate Code | Generate executable code |
| Convert to POM | Create page objects and tests |
| Download | Download generated project files |
| Copy Code | Copy generated code |
| Clear | Clear current recording after confirmation |
| Export | Export recording as JSON |
| Import | Import a recording |
 
Add playback speeds:

- Slow
- Normal (500ms)
- Fast
- Instant

Display the current status:

- Ready to Record
- Recording
- Recording Stopped
- Playing
- Passed
- Failed
- Debugging

---

# 6. Recorded Actions Management

Display recorded actions in an editable table.

Columns:

- Step
- Action
- Locator
- Value
- Status
- Edit
- Delete

Allow users to:

- Edit actions.
- Delete actions.
- Reorder steps.
- Duplicate actions.
- Add manual actions.
- Disable actions.
- Add assertions.
- Inspect locator details.

Save recordings in structured JSON.

Example:

```json
{
  "recording_name": "SauceDemo Login",
  "browser": "chromium",
  "language": "python",
  "framework": "pytest",
  "actions": [
    {
      "step": 1,
      "type": "navigate",
      "url": "https://www.saucedemo.com/",
      "status": "recorded"
    },
    {
      "step": 2,
      "type": "fill",
      "locator": "get_by_placeholder('Username')",
      "value": "standard_user",
      "status": "recorded"
    },
    {
      "step": 3,
      "type": "click",
      "locator": "get_by_role('button', name='Login')",
      "status": "recorded"
    }
  ]
}
```

Treat this as a simplified data model. Implement proper validation and secret redaction.

---

# 7. Assertions

Recording must support adding assertions to a test.

Provide assertion actions:

### Assert Visibility
Verify that an element is visible.

### Assert Text
Verify the expected text.

### Assert Value
Verify an input value.

### Assert URL
Verify the current URL.

### Assert Snapshot
Capture and compare an accessibility snapshot where supported.

### Assert Enabled
Verify that an element is enabled.

### Assert Count
Verify the number of matching elements.

Example:

```python
from playwright.sync_api import expect

expect(page.get_by_role("heading", name="Products")).to_be_visible()
```

Important: Do not assume every click or fill action has an expected business outcome. Assertions must be explicitly added or generated through a supported assertion workflow and reviewed by the tester.

---

# 8. Playback Engine

When Playback is clicked:

1. Load the selected recording.
2. Launch the configured browser.
3. Execute recorded actions sequentially.
4. Display the current step.
5. Capture step execution results.
6. Capture screenshots when enabled.
7. Record exceptions and logs.
8. Display the final execution summary.

Display:

- Total steps
- Passed steps
- Failed steps
- Skipped steps
- Execution duration
- Current step
- Failure reason

Use Playwright's auto-waiting and locator behavior.

Avoid unnecessary hardcoded sleeps.

Provide useful error messages for:

- Locator not found.
- Multiple matching elements.
- Element not visible.
- Timeout.
- Navigation failure.
- Browser launch failure.
- Assertion failure.

---

# 9. Generated Code Workspace

Follow the screenshots and provide six tabs.

## Tab 1: Test Code

Display generated automation scripts.

Features:

- Syntax highlighting.
- Copy.
- Download.
- Edit.
- Regenerate.
- Validate generated code.

Python example:

```python
from playwright.sync_api import Page, expect

def test_login(page: Page):
    page.goto("https://www.saucedemo.com/")

    page.get_by_placeholder("Username").fill("standard_user")
    page.get_by_placeholder("Password").fill("secret_sauce")

    page.get_by_role("button", name="Login").click()

    expect(page.get_by_text("Products")).to_be_visible()
```

## Tab 2: Page Objects

Convert recorded scripts into reusable page classes.

Example:

```text
generated_project/
│
├── tests/
│   └── test_login.py
│
├── pages/
│   └── login_page.py
│
├── config/
│   └── settings.py
│
├── utilities/
│   └── helpers.py
│
├── test_data/
│   └── login_data.json
│
├── conftest.py
└── requirements.txt
```

Requirements:

- Keep locators in page classes.
- Keep reusable actions in page methods.
- Keep test assertions in test files.
- Avoid duplicate code.
- Use meaningful method names.
- Separate test data from test logic.

## Tab 3: Config Files

Display:

- Pytest configuration.
- Playwright configuration where applicable.
- Requirements file.
- Environment configuration.
- Browser configuration.
- Logging configuration.

## Tab 4: Network

Display network requests observed during managed browser execution.

Columns:

- Request URL
- HTTP method
- Status code
- Resource type
- Duration
- Request outcome

Allow filtering and searching.

Important: Network observation is not equivalent to API test generation. Playwright Codegen does not automatically convert observed requests into API test cases.

Do not expose cookies, authentication headers, access tokens, or secrets.

## Tab 5: Screenshots

Implement a Visual Regression workspace.

### Manual Capture
- Capture a screenshot on demand.
- Allow capture of the current managed browser page.

### Automatic Capture
- Capture screenshots during playback.
- Capture screenshots during debugging.
- Associate screenshots with action numbers and timestamps.

### Save Baseline
- Save a screenshot as the reference baseline.
- Associate it with a test and browser configuration.

### Compare
- Compare current screenshots against saved baselines.
- Highlight visual differences.
- Show percentage of changed pixels.
- Provide configurable comparison thresholds.

### Timeline
Display screenshots in execution order with:

- Step number
- Action name
- Timestamp
- Execution status
- Screenshot preview

### Clear All
Clear screenshot history after confirmation.

Use actual image comparison logic. Account for dynamic content, fonts, animations, and viewport differences.

## Tab 6: Debugger

Implement a step-by-step debugger.

Controls:

- Start Debug
- Step
- Continue
- Pause
- Stop

### Actions Panel

Display:

- All recorded actions.
- Current action.
- Completed actions.
- Failed actions.
- Breakpoints.

### Current State Panel

Display:

- Current step.
- Execution status.
- Current URL.
- Latest error.
- Page preview or latest screenshot.

### Breakpoints

Allow testers to:

- Add breakpoints.
- Remove breakpoints.
- Pause at selected steps.
- Resume execution.

Debugger must execute real Playwright actions. Do not implement a fake debugger that only changes frontend status labels.

---

# 10. Refactoring and Framework Conversion

Recorded code is a starting point, not production-ready automation.

Provide a conversion workflow.

### Step 1: Review

Identify:

- Duplicate actions.
- Unnecessary navigation.
- Weak locators.
- Hardcoded values.
- Missing assertions.

### Step 2: Refactor

- Remove redundant actions.
- Improve locator stability.
- Add meaningful assertions.
- Replace fixed waits with proper conditions.
- Improve naming and readability.

### Step 3: Convert to POM

- Identify application pages.
- Create page classes.
- Move locators into page classes.
- Create reusable methods.
- Keep assertions in test files.

### Step 4: Externalize Test Data

Support:

- JSON
- Environment variables
- Configuration files

Do not hardcode passwords or access tokens.

### Step 5: Validate

Run generated tests and verify that the generated project actually works.

---

# 11. Advanced Recording Features

## Browser Selection

Support:

- Chromium
- Firefox
- WebKit

Allow recording and playback using the selected browser.

## Browser Configuration

Support:

- Headed mode
- Headless mode
- Viewport size
- Browser context configuration
- Optional device emulation

Device emulation does not replace real-device mobile testing.

## Network Observation

Observe requests and responses during browser execution.

Help QA engineers identify:

- API endpoints.
- HTTP methods.
- Status codes.
- Failed requests.
- Request timing.

Do not present this as automatic API test generation.

## Custom Locator Strategy

Allow configurable preferences for:

- `data-testid`
- Role
- Label
- Placeholder
- Text
- CSS
- XPath

Prioritize accessibility-friendly and stable locators.

---

# 12. Pytest Integration

Generated Python scripts must be compatible with Pytest.

Support:

- Fixtures.
- Setup and teardown.
- Test grouping.
- Markers.
- Assertions.
- Test data.
- Browser configuration.

Suggested project structure:

```text
playwright_framework/
│
├── tests/
│   ├── test_login.py
│   └── test_checkout.py
│
├── pages/
│   ├── login_page.py
│   └── checkout_page.py
│
├── utilities/
│   ├── config_reader.py
│   └── logger.py
│
├── test_data/
│   └── test_data.json
│
├── reports/
├── screenshots/
├── conftest.py
├── pytest.ini
└── requirements.txt
```

Allow users to run:

```bash
pytest -v
```

Also support:

```bash
pytest -v --headed
```

where the configured test runner supports the option.

---

# 13. CI/CD Readiness

Generated automation projects should be suitable for future CI/CD integration.

Prepare support for:

- Jenkins
- GitHub Actions
- Azure DevOps
- GitLab CI

Include:

- Requirements installation.
- Browser installation.
- Test execution.
- Report generation.
- Screenshot and trace artifacts.
- Exit-code handling.

Do not claim CI integration is complete until an actual pipeline has been tested.

---

# 14. Backend Architecture

Use modular FastAPI services.

Suggested structure:

```text
playwright-helper/
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   │   ├── recording_routes.py
│   │   │   ├── playback_routes.py
│   │   │   ├── codegen_routes.py
│   │   │   ├── pom_routes.py
│   │   │   ├── screenshot_routes.py
│   │   │   └── debugger_routes.py
│   │   ├── services/
│   │   │   ├── codegen_service.py
│   │   │   ├── recording_service.py
│   │   │   ├── playback_service.py
│   │   │   ├── locator_service.py
│   │   │   ├── code_generator.py
│   │   │   ├── pom_generator.py
│   │   │   ├── screenshot_service.py
│   │   │   └── debugger_service.py
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── database/
│   │   └── websocket/
│   ├── requirements.txt
│   └── tests/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   └── App.tsx
│   └── package.json
│
├── recordings/
├── generated/
├── screenshots/
├── reports/
├── logs/
├── run.bat
└── README.md
```

Use REST APIs for configuration and recording management.

Use WebSockets for live recording updates and execution progress.

---

# 15. Security and Reliability

- Mask password inputs.
- Redact authentication tokens.
- Never expose credentials in generated scripts.
- Validate target URLs.
- Restrict local file access.
- Manage browser processes safely.
- Clean up browser sessions after execution.
- Handle browser crashes.
- Handle recording interruptions.
- Store recordings safely.
- Avoid arbitrary command execution.
- Do not execute generated scripts without appropriate user authorization.

---

# 16. Development Phases

Implement incrementally.

### Phase 1 — Foundation
- Create React frontend.
- Create FastAPI backend.
- Configure SQLite.
- Create `run.bat`.
- Build the main workspace.

### Phase 2 — Configuration
- Target URL.
- Language.
- Browser.
- Framework.
- Headless mode.
- Configuration validation.

### Phase 3 — Native Codegen
- Launch Codegen.
- Manage process lifecycle.
- Save generated output.
- Handle stop and cleanup.
- Display recording status.

### Phase 4 — Structured Recording
- Capture browser actions.
- Store JSON recordings.
- Display action table.
- Edit and delete actions.
- Export and import.

### Phase 5 — Playback
- Load saved recording.
- Execute actions.
- Display pass/fail results.
- Capture logs and errors.

### Phase 6 — Code Generation
- Generate Python scripts.
- Add TypeScript and JavaScript targets.
- Implement Pytest integration.
- Add code editor and download.

### Phase 7 — POM Conversion
- Detect page groups.
- Create page classes.
- Generate test files.
- Generate configuration and fixtures.

### Phase 8 — Screenshots and Network
- Manual screenshot.
- Automatic screenshot.
- Baseline capture.
- Visual comparison.
- Network activity viewer.

### Phase 9 — Debugger
- Step execution.
- Continue.
- Pause.
- Stop.
- Breakpoints.
- Current state.

### Phase 10 — Validation and Documentation
- End-to-end tests.
- Error handling.
- Security review.
- README.
- User guide.
- Final validation.

---

# 17. AI Coding Agent Instructions

When using GitHub Copilot, Claude Code, or Cursor:

1. Inspect the existing repository before making changes.
2. Read this entire SKILL.md.
3. Do not generate the whole application in one step.
4. Implement one development phase at a time.
5. Keep the application runnable after each phase.
6. Build actual backend functionality.
7. Connect every frontend action to a real operation.
8. Use reusable components.
9. Store recordings as structured JSON.
10. Use WebSockets for live updates.
11. Handle errors and process cleanup.
12. Add tests for critical functionality.
13. Do not mark incomplete features as complete.
14. Update `PROGRESS.md` after each phase.
15. Document known limitations.

For every feature, follow this cycle:

**Understand → Design → Implement → Integrate → Run → Test → Fix → Document**

Before proceeding to the next phase, verify the current phase.

---

# 18. Definition of Done

The project is complete only when:

- Application starts using `run.bat`.
- Configuration works.
- Browser launches successfully.
- Recording captures actual interactions.
- Actions appear in the action table.
- Recordings can be saved and loaded.
- Playback executes actual browser actions.
- Generated scripts are executable.
- POM conversion generates reusable files.
- Screenshots are captured.
- Visual comparisons work.
- Network activity is displayed accurately.
- Debugger executes individual steps.
- Breakpoints work.
- Import and export work.
- Errors are displayed clearly.
- Sensitive data is protected.
- Documentation is available.

## Final Development Priority

Build the following complete workflow first:

**SauceDemo → Start Recording → Login → Add Product to Cart → Open Cart → Checkout → Stop Recording → Save → Generate Python Code → Convert to POM → Playback → View Results.**

Do not start advanced features until this complete workflow works reliably.

The objective is to deliver a real Playwright QA engineering helper that can be used in day-to-day testing projects, not merely a visual demonstration.