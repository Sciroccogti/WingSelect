@echo off
setlocal
cd /d "%~dp0"
title Airshow Select setup - Python 3.15 x64 and CUDA 13.0
echo Airshow Select setup for standard Python 3.15 x64.
echo Downloads several GB of packages and model weights on first setup.
echo.

if exist ".venv\Scripts\python.exe" goto existing
py -3.15 -c "import sys,sysconfig,platform; assert sys.version_info[:2]==(3,15) and sys.maxsize>2**32 and platform.machine().lower() in ('amd64','x86_64') and not sysconfig.get_config_var('Py_GIL_DISABLED')" >nul 2>&1
if errorlevel 1 goto try_python
py -3.15 -m venv .venv
if errorlevel 1 goto fail
goto existing

:try_python
python -c "import sys,sysconfig,platform; assert sys.version_info[:2]==(3,15) and sys.maxsize>2**32 and platform.machine().lower() in ('amd64','x86_64') and not sysconfig.get_config_var('Py_GIL_DISABLED')" >nul 2>&1
if errorlevel 1 goto no_python
python -m venv .venv
if errorlevel 1 goto fail

:existing
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys,sysconfig,platform; assert sys.version_info[:2]==(3,15) and sys.maxsize>2**32 and platform.machine().lower() in ('amd64','x86_64') and not sysconfig.get_config_var('Py_GIL_DISABLED')"
if errorlevel 1 goto wrong_version

"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto fail
"%PY%" -m pip install --only-binary=:all: torch==2.14.1+cu130 torchvision==0.29.1+cu130 --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple
if errorlevel 1 goto fail
"%PY%" -m pip install --only-binary=:all: -r backend\requirements_py315.txt
if errorlevel 1 goto fail
"%PY%" -m pip check
if errorlevel 1 goto fail
"%PY%" backend\main.py --setup
if errorlevel 1 goto fail

echo Testing real CUDA inference with YOLO11s...
"%PY%" -c "import torch,torchvision,rawpy,cv2,lxml.etree; from PIL import Image; from ultralytics import YOLO; assert torch.cuda.is_available(), 'CUDA unavailable'; print('GPU:',torch.cuda.get_device_name(0)); print('GPU architectures:',torch.cuda.get_arch_list()); m=YOLO('models/yolo11s.pt'); m.predict(source=Image.new('RGB',(640,640)), imgsz=1280, device=0, half=True, verbose=False); print('YOLO CUDA inference test: OK')"
if errorlevel 1 goto gpu_fail

echo.
echo Setup finished. Add or reload the AirshowSelect.lrplugin directory in Lightroom Classic.
pause
exit /b 0

:wrong_version
echo Existing .venv is not standard Python 3.15 x64. Nothing has been removed.
echo Close Lightroom and rename .venv to .venv-old, then run this again.
echo Keep state, jobs, and models folders; they contain your backups and weights.
echo Alternatively, continue using an existing working Python 3.11 environment.
pause
exit /b 1

:no_python
echo Standard Python 3.15 x64 was not found. Do not install the free-threaded 3.15t build.
echo Using Python Install Manager: pymanager install 3.15
echo Or visit https://www.python.org/downloads/windows/
pause
exit /b 1

:gpu_fail
echo.
echo Packages installed, but the CUDA inference test failed.
echo Update your NVIDIA driver for CUDA 13.0 and run check_gpu.bat.
echo CPU mode may be available but will be slower. Do not assume GPU acceleration works.
pause
exit /b 1

:fail
echo.
echo Setup failed. Read the error above. Check network, disk space, NVIDIA driver and Python.
pause
exit /b 1
