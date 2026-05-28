@echo off
title OmniPublish Studio
cd /d "%~dp0"

:: Check venv exists
if not exist "venv\Scripts\python.exe" (
    echo [SETUP] Creating virtual environment for desktop app...
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -r requirements.txt
    echo [DONE] Setup complete.
) else (
    call venv\Scripts\activate.bat
)

echo [START] Launching OmniPublish Studio...
python app.py
