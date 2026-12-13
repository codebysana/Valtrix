@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Create the Python environment first. See README.md for setup.
    pause
    exit /b 1
)
"venv\Scripts\python.exe" -m streamlit run dashboard.py --server.address 127.0.0.1 --server.headless false --browser.serverAddress 127.0.0.1 --browser.gatherUsageStats false
if errorlevel 1 pause
