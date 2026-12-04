@echo off
rem Unified QA Framework launcher (Skill.md section 3).
rem Checks Python, prepares .venv, verifies dependencies and Playwright Chromium,
rem starts the portal on http://127.0.0.1:8080, waits until it is healthy and opens it.
setlocal EnableExtensions
cd /d "%~dp0"
if not exist logs mkdir logs
set "LOG=logs\run.log"
set "PORT=8080"
set "URL=http://127.0.0.1:%PORT%"
echo [%date% %time%] run.bat started > "%LOG%"

echo [1/6] Checking Python...
where python >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python 3.12+ was not found on PATH. Install it from https://www.python.org/ and retry.
  echo ERROR: python not on PATH >> "%LOG%"
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 (
  echo ERROR: Python 3.12 or newer is required.
  python --version >> "%LOG%" 2>&1
  exit /b 1
)

echo [2/6] Preparing virtual environment...
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv >> "%LOG%" 2>&1
  if errorlevel 1 ( echo ERROR: could not create .venv - see %LOG% & exit /b 1 )
)
set "PY=.venv\Scripts\python.exe"

echo [3/6] Checking dependencies...
"%PY%" -c "import flask, playwright, pytest, yaml, sqlalchemy, jsonschema, qa_framework, portal" >nul 2>&1
if errorlevel 1 (
  echo        Installing requirements into .venv ^(first run only^)...
  "%PY%" -m pip install -r requirements.txt >> "%LOG%" 2>&1 && "%PY%" -m pip install --no-deps -e . >> "%LOG%" 2>&1
  if errorlevel 1 ( echo ERROR: dependency installation failed - see %LOG% & exit /b 1 )
)

echo [4/6] Checking Playwright Chromium...
"%PY%" -c "from pathlib import Path; from playwright.sync_api import sync_playwright; p = sync_playwright().start(); ok = Path(p.chromium.executable_path).exists(); p.stop(); raise SystemExit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 (
  echo        Installing Chromium for Playwright...
  "%PY%" -m playwright install chromium >> "%LOG%" 2>&1
  if errorlevel 1 ( echo ERROR: Playwright browser install failed - see %LOG% & exit /b 1 )
)

echo [5/6] Starting portal on %URL% ...
powershell -NoProfile -Command "try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%URL%/').StatusCode } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 (
  echo        Portal is already running.
  goto open
)
start "QA Portal" /min cmd /c ""%PY%" -m portal --port %PORT% >> logs\portal.log 2>&1"

echo [6/6] Waiting for the portal to become healthy...
powershell -NoProfile -Command "$deadline=(Get-Date).AddSeconds(30); while((Get-Date) -lt $deadline){ try { if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%URL%/').StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Milliseconds 500 }; exit 1"
if errorlevel 1 (
  echo ERROR: the portal did not respond within 30 seconds. See logs\portal.log
  exit /b 1
)

:open
echo Portal ready: %URL%
echo [%date% %time%] portal healthy at %URL% >> "%LOG%"
start "" "%URL%"
endlocal
