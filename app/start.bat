@echo off
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
    echo [CampusRelay] Python was not found. Please install Python 3.12+ and add it to PATH.
    pause
    exit /b 1
)

python -m app.server %*
set "EXIT_CODE=%ERRORLEVEL%"
endlocal & exit /b %EXIT_CODE%
