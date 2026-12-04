# Automation Framework

Unified QA automation framework for **UI, API and database** testing in Python, with a local
web portal for recording, building, running and reviewing tests.

| Folder | What it is |
|---|---|
| [`E2E_QA_Framework/`](E2E_QA_Framework/README.md) | The framework: engine (`qa_framework/`), portal (`portal/`), projects under test (`projects/`), framework self-tests. **Start here.** |
| [`rest-assured-java-project/`](rest-assured-java-project/README.md) | Reference REST Assured + TestNG suite (Java, with a Python port) that the API Studio's Java export follows. |
| [`Skill.md`](Skill.md) | Specification of the Playwright Record & Play helper that the UI Studio implements. |

## Quick start (Windows)

```powershell
git clone https://github.com/madhavarao47/Automation-Framework.git
cd Automation-Framework\E2E_QA_Framework
copy projects\saucedemo\.env.example projects\saucedemo\.env   # then fill in the values
run.bat                                                       # sets up .venv, Chromium, opens http://127.0.0.1:8080
```

Requirements: Python 3.12+. Secrets live only in each project's `.env` (git-ignored); CI reads them
from repository secrets (`UI_USERNAME`, `UI_PASSWORD`, `API_USERNAME`, `API_PASSWORD`).

See [`E2E_QA_Framework/README.md`](E2E_QA_Framework/README.md) for the full guide and
[`E2E_QA_Framework/PROGRESS.md`](E2E_QA_Framework/PROGRESS.md) for feature status and known limitations.
