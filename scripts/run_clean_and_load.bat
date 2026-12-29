@echo off
rem Paths are relative to this file, so the project can live in any folder.
cd /d "%~dp0.."
if not exist logs mkdir logs
set PYTHONUTF8=1
"venv\Scripts\python.exe" -m src.loading.run_clean_and_load >> "logs\task_scheduler_clean_and_load.log" 2>&1
exit /b %ERRORLEVEL%
