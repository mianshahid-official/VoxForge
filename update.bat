@echo off
setlocal enabledelayedexpansion
title VoxForge Studio - Updater
cd /d "%~dp0"

echo ============================================================
echo   VoxForge Studio - One-Click GitHub Updater
echo ============================================================
echo.

set "REPO_URL=https://github.com/mianshahid-official/VoxForge"
set "ZIP_URL=https://github.com/mianshahid-official/VoxForge/archive/refs/heads/main.zip"

if exist ".git" (
    where git >nul 2>nul
    if !errorlevel! equ 0 (
        set "REMOTE_NAME=origin"
        git remote get-url voxforge >nul 2>nul
        if !errorlevel! equ 0 set "REMOTE_NAME=voxforge"

        echo [1/3] Git repository detected ^(!REMOTE_NAME!^). Fetching latest updates from GitHub...
        git fetch !REMOTE_NAME! main
        if !errorlevel! neq 0 (
            echo [WARN] Git fetch failed. Falling back to direct GitHub ZIP download...
            goto :zip_update
        )
        echo [2/3] Updating local tracked files to !REMOTE_NAME!/main...
        echo       ^(Preserving local API keys, user_settings.json, .venv, and projects/^)
        git reset --hard !REMOTE_NAME!/main
        if !errorlevel! neq 0 (
            echo [ERROR] Git reset failed.
            pause
            exit /b 1
        )
        goto :post_update
    )
)

:zip_update
echo [1/3] Downloading latest release archive from GitHub...
set "TMP_DIR=%TEMP%\voxforge_update_%RANDOM%"
set "ZIP_FILE=%TMP_DIR%\main.zip"
mkdir "%TMP_DIR%" >nul 2>nul

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -Uri '%ZIP_URL%' -OutFile '%ZIP_FILE%' -UseBasicParsing"
if not exist "%ZIP_FILE%" (
    echo [ERROR] Failed to download %ZIP_URL%. Check your internet connection.
    rmdir /s /q "%TMP_DIR%" >nul 2>nul
    pause
    exit /b 1
)

echo [2/3] Extracting archive...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ProgressPreference = 'SilentlyContinue'; Expand-Archive -Path '%ZIP_FILE%' -DestinationPath '%TMP_DIR%\extracted' -Force"
if not exist "%TMP_DIR%\extracted\VoxForge-main" (
    echo [ERROR] Failed to extract archive.
    rmdir /s /q "%TMP_DIR%" >nul 2>nul
    pause
    exit /b 1
)

echo [3/3] Updating files ^(preserving local API keys, settings, node_modules, and projects^)...
robocopy "%TMP_DIR%\extracted\VoxForge-main" "%CD%" /E /XD ".git" ".venv" "venv" "projects" "__pycache__" "node_modules" /XF "groq api.txt" "gemini api.txt" "user_settings.json" ".env" /NFL /NDL /NJH /NJS /NC /NS
set "RC=!errorlevel!"
rmdir /s /q "%TMP_DIR%" >nul 2>nul

if !RC! gtr 7 (
    echo.
    echo [ERROR] File copy finished with robocopy code !RC!.
    pause
    exit /b 1
)

:post_update
echo.
echo [3/3] Refreshing dependencies if needed...
set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" set "PY_EXE=.venv\Scripts\python.exe"
"%PY_EXE%" -m pip install -r requirements.txt -q >nul 2>nul

where npm >nul 2>nul
if !errorlevel! equ 0 (
    if exist "app\engines\stickadox\package.json" (
        if exist "app\engines\stickadox\node_modules" (
            echo       Rebuilding Stickadox bundle...
            pushd "app\engines\stickadox"
            call npm run build >nul 2>nul
            popd
        )
    )
)

echo.
echo [OK] VoxForge Studio updated cleanly! Run run.bat to launch.
pause
exit /b 0
