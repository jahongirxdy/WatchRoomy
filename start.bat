@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PY_EXE="

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if !errorlevel! equ 0 set "PY_EXE=.venv\Scripts\python.exe"
)

if not defined PY_EXE (
    py -3 -c "import sys" >nul 2>&1
    if !errorlevel! equ 0 set "PY_EXE=py -3"
)

if not defined PY_EXE (
    python -c "import sys; assert sys.version_info[0] == 3" >nul 2>&1
    if !errorlevel! equ 0 set "PY_EXE=python"
)

if not defined PY_EXE (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" (
            "%%~fD\python.exe" -c "import sys" >nul 2>&1
            if !errorlevel! equ 0 set "PY_EXE=%%~fD\python.exe"
        )
    )
)

if not defined PY_EXE (
    echo [setup] Python 3 not found. Attempting automatic install via winget...
    where winget >nul 2>&1
    if !errorlevel! equ 0 (
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
            if exist "%%~fD\python.exe" set "PY_EXE=%%~fD\python.exe"
        )
        if not defined PY_EXE (
            py -3 -c "import sys" >nul 2>&1
            if !errorlevel! equ 0 set "PY_EXE=py -3"
        )
    )
)

if not defined PY_EXE (
    echo.
    echo ERROR: Python 3 is required to run WatchRoomy.
    echo Opening the official Python download page...
    echo Please run the installer with "Add Python to PATH" checked, then double-click start.bat again.
    start "" "https://www.python.org/downloads/windows/"
    pause
    exit /b 1
)

if "%PY_EXE%"=="py -3" (
    py -3 launch.py %*
) else (
    "%PY_EXE%" launch.py %*
)

if errorlevel 1 (
    echo.
    pause
    exit /b 1
)
