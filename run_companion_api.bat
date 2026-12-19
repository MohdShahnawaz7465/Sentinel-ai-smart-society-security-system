@echo off
title Sentinel AI - Resident Companion Web & API Server
cd /d "C:\Users\Admin\Desktop\Sentinel-APP"
echo Starting Sentinel AI Resident Companion API on http://localhost:8000 ...
echo Residents on the same Wi-Fi can open http://YOUR-PC-IP:8000 on their phone!
.\venv\Scripts\python.exe -m uvicorn api.server:app --host 0.0.0.0 --port 8000
if errorlevel 1 (
    echo.
    echo Companion API stopped with an error.
    pause
)
