@echo off
title Sentinel AI - Smart Society Security System
cd /d "%~dp0"
echo Starting Sentinel AI...
.\venv\Scripts\python.exe main.py
if errorlevel 1 (
    echo.
    echo Sentinel AI stopped with an error.
    pause
)
