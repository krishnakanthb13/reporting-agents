@echo off
setlocal
title ReportAgent - Autonomous Reporting Framework

cd /d "%~dp0"

echo ======================================================================
echo           ReportAgent - Autonomous Reporting Framework POC
echo ======================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found in your system PATH.
    echo Please install Python 3.10+ and add it to your PATH.
    echo.
    pause
    exit /b 1
)

echo [OK] Python detected:
python --version
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.10 or newer is required.
    echo.
    pause
    exit /b 1
)
echo.

python -c "import fastapi, uvicorn, pydantic, dotenv, sqlparse" >nul 2>nul
if errorlevel 1 (
    echo [SETUP] Installing Python dependencies...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed.
        echo.
        pause
        exit /b 1
    )
    echo [OK] Dependencies installed.
    echo.
)

if not exist ".env" (
    if exist ".env.example" (
        echo [SETUP] Creating .env configuration from defaults...
        copy /y ".env.example" ".env" >nul
        if errorlevel 1 (
            echo [WARN] Could not create .env from .env.example; defaults will be used.
        ) else (
            echo [OK] Created .env file.
        )
        echo.
    )
)

python -c "import sys, core.config as c; sys.exit(0 if c.DB_PATH.exists() else 1)" >nul 2>nul
if errorlevel 1 (
    echo [SETUP] Database not found. Seeding sample business dataset...
    python seed_data.py
    if errorlevel 1 (
        echo [ERROR] Failed to seed database.
        echo.
        pause
        exit /b 1
    )
    echo [OK] Sample database created.
    echo.
) else (
    echo [OK] SQLite database detected.
    echo.
)

echo [LAUNCH] Starting ReportAgent server...
echo The dashboard will automatically open in your default browser.
echo Press Ctrl+C in this window to stop the server.
echo.

python server.py
if errorlevel 1 (
    echo [ERROR] Server exited with an error.
    pause
    exit /b 1
)

pause
