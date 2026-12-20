@echo off
setlocal
title Chronicle Builder - RKC Studio
cd /d "%~dp0"

echo ========================================
echo          CHRONICLE BUILD TOOL
echo              RKC STUDIO
echo ========================================
echo.
echo This script creates a local build environment
echo and packages Chronicle without UPX compression.
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python launcher was not found.
    echo Install Python 3.10 or newer and enable Add Python to PATH.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating an isolated build environment...
    py -3 -m venv .venv
    if errorlevel 1 goto failed
) else (
    echo [1/4] Using the existing local build environment...
)

echo.
echo [2/4] Installing project dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed

echo.
echo [3/5] Checking Python source files...
".venv\Scripts\python.exe" -m compileall -q app.py chronicle_backend.py
if errorlevel 1 goto failed

echo.
echo [4/5] Building Chronicle (onedir, no UPX)...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --noupx --name Chronicle --distpath dist --workpath build app.py
if errorlevel 1 goto failed

echo.
echo [5/5] Build completed.
echo.
echo Your application is here:
echo %CD%\dist\Chronicle\Chronicle.exe
echo.
echo Note: unsigned applications can still trigger antivirus heuristics.
echo Do not add an antivirus exclusion unless you have verified the detection.
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Copy the error text and send it for troubleshooting.
pause
exit /b 1
