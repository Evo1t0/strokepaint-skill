@echo off
chcp 65001 >nul
setlocal
set "PY=python"
where python >nul 2>nul || set "PY=py -3"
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
