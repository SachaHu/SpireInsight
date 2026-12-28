@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
 echo Missing local Python environment. See SpireInsight/README.md.
 pause
 exit /b 1
)
.venv\Scripts\python.exe -m SpireInsight.server --open
if errorlevel 1 pause
