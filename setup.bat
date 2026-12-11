@echo off
chcp 65001 >nul
setlocal
rem Pick the interpreter that should receive strokepaint dependencies.
rem 1) Prefer local Python 3.14 (path uses %%LOCALAPPDATA%%, no username -> safe to share)
set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if exist "%PY%" goto :gotpy
where python >nul 2>nul
if not errorlevel 1 (
  set "PY=python"
  goto :gotpy
)
set "PY=py -3"
:gotpy
echo Using interpreter: %PY%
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
