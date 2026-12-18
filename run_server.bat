@echo off
cd /d "%~dp0"
echo Starting EduNexa (local development server)...
rem Starts PostgreSQL in Docker if needed, checks the connection and applies migrations.
.\.venv\Scripts\python.exe setup_local.py --quiet
if errorlevel 1 (
    echo.
    echo EduNexa did not start: PostgreSQL is not ready. See the message above and docs\DATABASE.md.
    pause
    exit /b 1
)
echo Open your browser at http://127.0.0.1:8000/
echo Press Ctrl+C to stop.
echo.
.\.venv\Scripts\python.exe manage.py runserver
pause
