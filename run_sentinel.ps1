$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonPath = Join-Path $ProjectRoot "venv\Scripts\python.exe"

Set-Location $ProjectRoot

Write-Host "" 
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Sentinel AI - Secure Startup" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

if (-not (Test-Path $PythonPath)) {
    Write-Host "Virtual environment was not found:" -ForegroundColor Red
    Write-Host $PythonPath -ForegroundColor Yellow
    Write-Host "Create it with: py -3.12 -m venv venv" -ForegroundColor Yellow
    exit 1
}

Write-Host "[1/3] Updating database schema..." -ForegroundColor Green
& $PythonPath -m database.create_database
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[2/3] Running startup checks..." -ForegroundColor Green
& $PythonPath startup_check.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Startup checks failed. Fix the errors shown above." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "[3/3] Starting Sentinel AI..." -ForegroundColor Green
& $PythonPath main.py
exit $LASTEXITCODE
