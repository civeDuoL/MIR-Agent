@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -X utf8 agent.py --menu
) else (
    python -B -X utf8 agent.py --menu
)
pause
