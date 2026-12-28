@echo off
cd /d "%~dp0.."
echo Close the game and ModTheSpire first. Only the Advice Only profile will be installed.
private\steam-passive\.venv\Scripts\python.exe -X utf8 -m SpireInsight.steam_setup install
if errorlevel 1 goto failed
echo Launch Slay the Spire via Steam with Mods. Select SpireInsight - Advice Only. F7 cycles Chinese explanations. F8 toggles the overlay.
pause
exit /b 0
:failed
echo Installation failed. See SpireInsight\LIVE.md.
pause
exit /b 1
