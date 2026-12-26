@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run install_windows.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "import sys, torch, torchvision; print('Python:',sys.version); print('PyTorch:',torch.__version__); print('CUDA build:',torch.version.cuda); print('CUDA available:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU only'); print('CUDA architectures:',torch.cuda.get_arch_list()); assert torch.cuda.is_available(), 'CUDA unavailable'; print('CUDA tensor test:',(torch.ones(8,device='cuda')*2).sum().item()); print('CUDA NMS test:',torchvision.ops.nms(torch.tensor([[0.,0.,1.,1.]],device='cuda'),torch.tensor([.9],device='cuda'),.5).cpu().tolist())"
set "RESULT=%ERRORLEVEL%"
echo.
nvidia-smi
pause
exit /b %RESULT%
