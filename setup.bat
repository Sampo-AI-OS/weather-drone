@echo off
REM Setup script for High-Altitude Renewable Energy Drone System

echo.
echo ╔═══════════════════════════════════════════════════════════════════╗
echo ║     HIGH-ALTITUDE RENEWABLE ENERGY DRONE SYSTEM - SETUP            ║
echo ║                      DeepSite Initiative                          ║
echo ╚═══════════════════════════════════════════════════════════════════╝
echo.

REM Check if venv exists
if exist venv (
    echo ✓ Virtual environment already exists
) else (
    echo Creating virtual environment...
    python -m venv venv
    echo ✓ Virtual environment created
)

REM Activate venv
echo.
echo Activating virtual environment...
call venv\Scripts\activate.bat

REM Install requirements
echo.
echo Installing dependencies...
pip install -q sqlalchemy psycopg2-binary alembic
echo ✓ Core dependencies installed

REM Initialize database
echo.
echo Initializing database...
python database.py

REM Generate sample data
echo.
echo Generating sample data...
python sample_data.py

echo.
echo ╔═══════════════════════════════════════════════════════════════════╗
echo ║                    SETUP COMPLETE! ✓                             ║
echo ╚═══════════════════════════════════════════════════════════════════╝
echo.
echo To run the system in the future, use:
echo   1. .\venv\Scripts\activate.bat
echo   2. python main.py           (for interactive mode)
echo   3. python main.py --cli     (for CLI mode)
echo   4. python api_simulator.py  (for API simulation)
echo.
echo Environment is ready for development!
echo.
pause
