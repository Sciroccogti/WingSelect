@echo off
setlocal
cd /d "%~dp0"
title Airshow Select - autofocus matching model
if not exist ".venv\Scripts\python.exe" (
    echo Install the base plugin first with install_windows.bat.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" backend\main.py --setup-focus
if errorlevel 1 goto fail
if exist "tools\exiftool.exe" goto exif_ok
if exist "tools\exiftool\exiftool.exe" goto exif_ok
where exiftool >nul 2>&1
if errorlevel 1 goto exif_missing
:exif_ok
echo Segmentation model and ExifTool are available.
pause
exit /b 0
:exif_missing
echo Model installed; ExifTool must be installed separately.
echo In PowerShell: winget install --id OliverBetz.ExifTool -e
echo Or download official Windows archive at https://exiftool.org/
echo Extract exiftool.exe and exiftool_files together into the plugin tools folder.
echo Restart Lightroom after installing ExifTool on PATH.
pause
exit /b 1
:fail
echo Focus model setup failed. Check network and error above.
pause
exit /b 1
