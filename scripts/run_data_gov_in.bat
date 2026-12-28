@echo off
rem Paths are relative to this file, so the project can live in any folder.
cd /d "%~dp0.."
if not exist logs mkdir logs
set PYTHONUTF8=1
"venv\Scripts\python.exe" "src\ingestion\fetch_data_gov_in.py" >> "logs\task_scheduler_data_gov_in.log" 2>&1
exit /b %ERRORLEVEL%
