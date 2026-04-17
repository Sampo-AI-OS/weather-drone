#!/usr/bin/env powershell
# Setup script for High-Altitude Renewable Energy Drone System

Write-Host ""
Write-Host "╔═══════════════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║     HIGH-ALTITUDE RENEWABLE ENERGY DRONE SYSTEM - SETUP            ║" -ForegroundColor Cyan
Write-Host "║                      DeepSite Initiative                          ║" -ForegroundColor Cyan
Write-Host "╚═══════════════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

# Check if venv exists
if (Test-Path "venv") {
    Write-Host "✓ Virtual environment already exists" -ForegroundColor Green
} else {
    Write-Host "Creating virtual environment..." -ForegroundColor Yellow
    python -m venv venv
    Write-Host "✓ Virtual environment created" -ForegroundColor Green
}

# Activate venv
Write-Host ""
Write-Host "Activating virtual environment..." -ForegroundColor Yellow
& ".\venv\Scripts\Activate.ps1"

# Install requirements
Write-Host ""
Write-Host "Installing dependencies..." -ForegroundColor Yellow
pip install -q sqlalchemy psycopg2-binary alembic
Write-Host "✓ Core dependencies installed" -ForegroundColor Green

# Initialize database
Write-Host ""
Write-Host "Initializing database..." -ForegroundColor Yellow
python database.py

# Generate sample data
Write-Host ""
Write-Host "Generating sample data..." -ForegroundColor Yellow
python sample_data.py

Write-Host ""
Write-Host "╔═══════════════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║                    SETUP COMPLETE! ✓                             ║" -ForegroundColor Cyan
Write-Host "╚═══════════════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""
Write-Host "To run the system in the future, use:" -ForegroundColor Yellow
Write-Host "  1. .\venv\Scripts\activate.ps1" -ForegroundColor White
Write-Host "  2. python main.py           (for interactive mode)" -ForegroundColor White
Write-Host "  3. python main.py --cli     (for CLI mode)" -ForegroundColor White
Write-Host "  4. python api_simulator.py  (for API simulation)" -ForegroundColor White
Write-Host ""
Write-Host "Environment is ready for development!" -ForegroundColor Green
Write-Host ""
