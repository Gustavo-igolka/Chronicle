@echo off
title Chronicle Builder - RKC Studio
cd /d "%~dp0"
echo ========================================
echo          CHRONICLE BUILD TOOL
echo              RKC STUDIO
echo ========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python launcher was not found.
    echo Install Python 3.10 or newer and enable Add Python to PATH.
    pause
    exit /b 1
)

echo [1/3] Installing build dependencies...
py -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed

echo.
echo [2/3] Building Chronicle...
py -m PyInstaller --noconfirm --clean --windowed --name Chronicle app.py
if errorlevel 1 goto failed

echo.
echo [3/3] Build completed.
echo.
echo Your application is here:
echo %CD%\dist\Chronicle\Chronicle.exe
echo.
echo You can create a desktop shortcut to this EXE.
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Copy the error text and send it for troubleshooting.
pause
exit /b 1
