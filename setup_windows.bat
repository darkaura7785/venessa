@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
if errorlevel 1 (
  echo.
  echo Setup failed. Read the error above, install the missing prerequisite, and run this file again.
  pause
  exit /b 1
)
echo.
pause
