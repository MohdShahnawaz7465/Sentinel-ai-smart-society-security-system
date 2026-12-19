@echo off
title Build Sentinel AI Standalone EXE
cd /d "C:\Users\Admin\Desktop\Sentinel-APP"

echo Checking PyInstaller in venv...
.\venv\Scripts\python.exe -m pip show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller...
    .\venv\Scripts\python.exe -m pip install pyinstaller
)

echo Building standalone Windows executable in dist\SentinelAI\ ...
.\venv\Scripts\python.exe -m PyInstaller --noconfirm --clean ^
    --name "SentinelAI" ^
    --windowed ^
    --icon "assets\sentinel.ico" ^
    --add-data "assets;assets" ^
    --add-data "models;models" ^
    --add-data "api\static;api\static" ^
    --hidden-import "uvicorn.logging" ^
    --hidden-import "uvicorn.loops.auto" ^
    --hidden-import "uvicorn.protocols.http.auto" ^
    --hidden-import "uvicorn.lifespan.on" ^
    main.py

if errorlevel 1 (
    echo Build failed. Check output above.
    pause
    exit /b 1
)

echo.
echo Build complete! Executable available at: dist\SentinelAI\SentinelAI.exe
pause
