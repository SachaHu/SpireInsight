@echo off
cd /d "%~dp0.."
private\steam-passive\.venv\Scripts\python.exe -X utf8 -m SpireInsight.steam_review --open
if errorlevel 1 pause
