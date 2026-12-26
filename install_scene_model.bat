@echo off
setlocal
cd /d "%~dp0"
title Airshow Select - flight scene model
if not exist ".venv\Scripts\python.exe" (
    echo Install the base plugin first with install_windows.bat.
    pause
    exit /b 1
)
set "PY=.venv\Scripts\python.exe"
echo Installing local OpenCLIP scene-classification support.
"%PY%" -m pip install --only-binary=:all: "open-clip-torch==4.3.0"
if errorlevel 1 goto fail
"%PY%" -m pip check
if errorlevel 1 goto fail
"%PY%" backend\main.py --setup-scene
if errorlevel 1 goto fail
echo Scene model ready. Photos are classified locally.
pause
exit /b 0
:fail
echo Scene setup failed. Check the error above. You can still select all-aircraft mode.
pause
exit /b 1
