@echo off
setlocal
title ReportAgent - Autonomous Reporting Framework

cd /d "%~dp0"

echo ======================================================================
echo           ReportAgent - Autonomous Reporting Framework POC
echo ======================================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found in your system PATH.
    echo Please install Python 3.10+ and add it to your PATH.
    echo.
    pause
    exit /b 1
)

echo [OK] Python detected:
python --version
echo.

if not exist ".env" (
    if exist ".env.example" (
        echo [SETUP] Creating .env configuration from defaults...
        copy /y ".env.example" ".env" >nul
        echo [OK] Created .env file.
        echo.
    )
)

if not exist "data\reporting_agent.db" (
    echo [SETUP] Database not found. Seeding sample business dataset...
    python seed_data.py
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to seed database.
        echo.
        pause
        exit /b 1
    )
    echo [OK] Sample database created.
    echo.
) else (
    echo [OK] SQLite database detected: data\reporting_agent.db
    echo.
)

echo [LAUNCH] Starting ReportAgent server...
echo The dashboard will automatically open in your default browser.
echo Press Ctrl+C in this window to stop the server.
echo.

python server.py

pause
