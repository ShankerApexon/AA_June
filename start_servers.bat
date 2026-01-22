@echo off
echo Starting AssureAlpha React App...
echo =================================

REM Set working directory to script location
cd /d "%~dp0"

REM Check if PowerShell is available
powershell -Command "& {Get-ExecutionPolicy}" >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: PowerShell is not available
    pause
    exit /b 1
)

REM Run the PowerShell script
powershell -ExecutionPolicy Bypass -File "start_servers.ps1"

pause