@echo off
setlocal enabledelayedexpansion
title VoxForge Studio - New PC Installer
color 0b
cd /d "%~dp0"

echo ============================================================
echo        VOXFORGE STUDIO - NEW PC SETUP / INSTALLER
echo ============================================================
echo.

:: 1. Check Python
python --version >nul 2>&1
if errorlevel 1 (
    color 0c
    echo [ERROR] Python is not installed or not in PATH!
    echo Install Python 3.11+ from https://www.python.org/downloads/
    echo Make sure to check "Add python.exe to PATH" during installation.
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [OK] %%v

:: 2. Check Node.js & npm
where node >nul 2>nul
if errorlevel 1 (
    color 0c
    echo [ERROR] Node.js is not installed or not in PATH!
    echo Install Node.js 18+ LTS from https://nodejs.org/
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node -v 2^>^&1') do echo [OK] Node.js %%v

where npm >nul 2>nul
if errorlevel 1 (
    color 0c
    echo [ERROR] npm was not found in PATH! Reinstall Node.js LTS.
    pause
    exit /b 1
)

:: 3. Check FFmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 (
    color 0e
    echo [WARN] FFmpeg was not found in PATH!
    echo        Final video rendering requires FFmpeg.
    echo        Install quickly via:  winget install Gyan.FFmpeg
    echo        Or download from:     https://www.gyan.dev/ffmpeg/builds/
    echo.
) else (
    echo [OK] FFmpeg found in PATH
)

echo.
echo [1/5] Creating Python virtual environment ^(.venv^)...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 (
        color 0c
        echo [ERROR] Failed to create .venv
        pause
        exit /b 1
    )
)
set "PY_EXE=%CD%\.venv\Scripts\python.exe"

echo [2/5] Installing Python dependencies ^(requirements.txt^)...
"%PY_EXE%" -m pip install --upgrade pip
"%PY_EXE%" -m pip install -r requirements.txt
if errorlevel 1 (
    color 0c
    echo [ERROR] pip install failed.
    pause
    exit /b 1
)

echo.
echo [3/5] Installing MapCast + Playwright Chromium...
pushd "app\engines\mapcast"
call npm install
if errorlevel 1 (
    popd
    color 0c
    echo [ERROR] npm install failed in app\engines\mapcast
    pause
    exit /b 1
)
call npx playwright install chromium
if errorlevel 1 (
    popd
    color 0c
    echo [ERROR] Playwright Chromium install failed.
    pause
    exit /b 1
)
popd

echo.
echo [4/5] Installing and building Stickadox engine...
pushd "app\engines\stickadox"
call npm install
if errorlevel 1 (
    popd
    color 0c
    echo [ERROR] npm install failed in app\engines\stickadox
    pause
    exit /b 1
)
call npm run build
if errorlevel 1 (
    popd
    color 0c
    echo [ERROR] npm run build failed in app\engines\stickadox
    pause
    exit /b 1
)
popd

echo.
echo [5/5] Creating starter config files ^(if missing^)...
if not exist ".env" if exist ".env.example" copy /y ".env.example" ".env" >nul
if not exist "groq api.txt" if exist "groq api.example.txt" copy /y "groq api.example.txt" "groq api.txt" >nul
if not exist "user_settings.json" if exist "user_settings.example.json" copy /y "user_settings.example.json" "user_settings.json" >nul

echo.
echo Verifying PySide6 UI import...
"%PY_EXE%" -c "import PySide6; print('[OK] PySide6 ready')"
if errorlevel 1 (
    color 0e
    echo [WARN] PySide6 import check failed. Check output above.
)

echo.
echo ============================================================
echo   [DONE] VoxForge Studio installation complete!
echo ============================================================
echo   Next steps:
echo     1. Add your API keys to "groq api.txt", "gemini api.txt", or ".env"
echo     2. Ensure FFmpeg is in PATH ^(winget install Gyan.FFmpeg^)
echo     3. Double-click run.bat to launch VoxForge Studio!
echo ============================================================
echo.
pause
exit /b 0
