@echo off
setlocal enabledelayedexpansion

title ReportAgent - Autonomous Reporting Framework POC

:: Ensure execution from script directory
cd /d "%~dp0"

echo ======================================================================
echo           ReportAgent - Autonomous Reporting Framework POC
echo ======================================================================
echo.

:: 1. Check Python installation
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python is not found in your PATH.
    echo Please install Python 3.10+ and add it to your system PATH.
    echo.
    pause
    exit /b 1
)

echo [OK] Python detected:
python --version
echo.

:: 2. Ensure .env exists (copy from .env.example if missing)
if not exist ".env" (
    if exist ".env.example" (
        echo [SETUP] .env not found. Copying defaults from .env.example...
        copy /y ".env.example" ".env" >nul
        echo [OK] Created .env with default configurations.
    )
)

:: 3. Read HOST and PORT from .env (fallback to 127.0.0.1:8096)
set HOST=127.0.0.1
set PORT=8096

if exist ".env" (
    for /f "usebackq tokens=1,2 delims==" %%A in (".env") do (
        set "KEY=%%A"
        set "VAL=%%B"
        if /i "!KEY!"=="HOST" if not "!VAL!"=="" set "HOST=!VAL!"
        if /i "!KEY!"=="PORT" if not "!VAL!"=="" set "PORT=!VAL!"
    )
)

:: 4. Check if SQLite database exists, seed if missing
if not exist "data\reporting_agent.db" (
    echo [SETUP] Database not found. Creating and seeding sample business data...
    python seed_data.py
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to initialize database.
        pause
        exit /b 1
    )
    echo [OK] Sample database created.
    echo.
) else (
    echo [OK] SQLite database detected (data\reporting_agent.db).
    echo.
)

:: 5. Open browser to configured host and port
echo [LAUNCH] Launching browser to http://!HOST!:!PORT! ...
start "" "http://!HOST!:!PORT!"

:: 6. Start the FastAPI server
echo [SERVER] Starting ReportAgent server on http://!HOST!:!PORT!
echo Press Ctrl+C in this terminal to stop the server.
echo.
python -m uvicorn server:app --host !HOST! --port !PORT!

pause
