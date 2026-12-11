@echo off
chcp 65001 >nul
setlocal
rem Pick the interpreter that has strokepaint dependencies installed.
rem 1) Prefer local Python 3.14 (path uses %%LOCALAPPDATA%%, no username -> safe to share)
set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if exist "%PY%" goto :gotpy
rem 2) Fall back to python on PATH
where python >nul 2>nul
if not errorlevel 1 (
  set "PY=python"
  goto :gotpy
)
rem 3) Last resort: py launcher
set "PY=py -3"
:gotpy
if "%~1"=="" (
  set /p IMG=Drop an image here or type its path: 
) else (
  set "IMG=%~1"
)
if not defined IMG goto :end
%PY% "%~dp0scripts\draw.py" "%IMG%"
:end
echo.
pause
