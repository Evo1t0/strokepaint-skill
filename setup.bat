@echo off
chcp 65001 >nul
setlocal
set "PY=python"
where python >nul 2>nul || set "PY=py -3"
echo [1/3] Install Python packages
%PY% -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto :fail
echo [2/3] Install Playwright Chromium
%PY% -m playwright install chromium
if errorlevel 1 goto :fail
echo [3/3] Check ffmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo ffmpeg NOT FOUND. Download ffmpeg essentials and add its bin dir to PATH.
) else (
  echo ffmpeg OK
)
echo.
echo Setup done. Drag an image onto run_draw.bat to start.
goto :end
:fail
echo Setup failed.
:end
pause
