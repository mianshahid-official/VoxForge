@echo off
setlocal
title VoxForge Studio - Modal Cloud Runner
cd /d "%~dp0"
set "MODAL_PROFILE=joybenny444"

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PY_EXE=venv\Scripts\python.exe"
)

"%PY_EXE%" -W "ignore::DeprecationWarning:modal" -u "scripts\modal_run.py" %*
echo.
pause
