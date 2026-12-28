@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Missing local Python environment. See SpireInsight\LIVE.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m SpireInsight.trial
if errorlevel 1 pause
