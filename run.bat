@echo off
setlocal
title VoxForge Studio
color 0b

echo =======================================================
echo                   VOXFORGE STUDIO
echo =======================================================
echo.

cd /d "%~dp0"
set "PYTHONPATH=%~dp0"

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PY_EXE=venv\Scripts\python.exe"
)

"%PY_EXE%" --version >nul 2>&1
if errorlevel 1 (
    color 0c
    echo [ERROR] Python is not found in PATH and no .venv was found!
    echo Run install.bat first, or install Python 3.10+ with 'Add python.exe to PATH'.
    echo.
    pause
    exit /b 1
)

echo Using Python: %PY_EXE%
echo Launching VoxForge Desktop Studio...
echo.

"%PY_EXE%" "app\main.py" %*
if errorlevel 1 (
    echo.
    color 0c
    echo [VoxForge Notice] Application closed with error. Check crash.log if needed.
    echo.
    pause
    exit /b 1
)

exit /b 0
