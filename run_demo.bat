@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting KG-HybridReasoner...
where py >nul 2>nul
if %errorlevel%==0 (
    py run_demo.py %*
) else (
    python run_demo.py %*
)
if errorlevel 1 (
    echo.
    echo Demo exited with an error. Python 3.10 or newer is required.
    pause
)
