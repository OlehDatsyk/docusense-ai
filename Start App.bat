@echo off
setlocal EnableExtensions EnableDelayedExpansion
title DocuSense AI - Starting Up

echo ==================================================
echo DocuSense AI - Starting Up
echo AI-Powered Document Understanding ^& Extraction
echo Was made by Oleh Datsyk
echo =================================================
echo.

REM ---------------------------------------------------------------
REM 1. Move to this script's own folder (works even if double-clicked
REM    from a different working directory, or if the path has spaces).
REM ---------------------------------------------------------------
cd /d "%~dp0"
echo [1/13] Working directory: %cd%

REM ---------------------------------------------------------------
REM 2. Confirm this looks like the DocuSense AI project folder.
REM ---------------------------------------------------------------
if not exist "app.py" (
    echo.
    echo ERROR: app.py was not found in this folder.
    echo Please make sure "Start App.bat" is inside the DocuSense AI project folder.
    echo.
    pause
    exit /b 1
)
echo [2/13] Found app.py

if not exist "requirements.txt" (
    echo.
    echo ERROR: requirements.txt was not found in this folder.
    echo.
    pause
    exit /b 1
)
echo [3/13] Found requirements.txt

REM ---------------------------------------------------------------
REM 3. Check that Python is installed and reachable.
REM ---------------------------------------------------------------
where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo ERROR: Python was not found on PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo and make sure "Add Python to PATH" is checked during installation.
    echo.
    pause
    exit /b 1
)
echo [4/13] Python found:
python --version

REM ---------------------------------------------------------------
REM 4. Detect a missing, broken, or copied-from-another-machine venv
REM    and recreate it if necessary.
REM ---------------------------------------------------------------
set "NEED_NEW_VENV=0"
if not exist "venv\Scripts\python.exe" (
    set "NEED_NEW_VENV=1"
) else (
    "venv\Scripts\python.exe" -c "import sys" >nul 2>nul
    if errorlevel 1 set "NEED_NEW_VENV=1"
)

if "%NEED_NEW_VENV%"=="1" (
    echo [5/13] Existing virtual environment missing or broken - recreating it...
    if exist "venv" rmdir /s /q "venv"
    python -m venv venv
    if errorlevel 1 (
        echo.
        echo ERROR: Failed to create the virtual environment.
        echo.
        pause
        exit /b 1
    )
) else (
    echo [5/13] Existing virtual environment looks OK.
)

REM ---------------------------------------------------------------
REM 5. Activate the virtual environment.
REM ---------------------------------------------------------------
call "venv\Scripts\activate.bat"
if errorlevel 1 (
    echo.
    echo ERROR: Failed to activate the virtual environment.
    echo.
    pause
    exit /b 1
)
echo [6/13] Virtual environment activated.

REM ---------------------------------------------------------------
REM 6. Upgrade pip quietly, then install dependencies.
REM ---------------------------------------------------------------
echo [7/13] Upgrading pip...
python -m pip install --upgrade pip >nul

echo [8/13] Installing dependencies from requirements.txt (this can take a minute)...
pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: Failed to install one or more dependencies.
    echo Check your internet connection and try again.
    echo.
    pause
    exit /b 1
)

REM ---------------------------------------------------------------
REM 7. Ensure a .env file exists.
REM ---------------------------------------------------------------
if not exist ".env" (
    echo [9/13] No .env file found - creating one from .env.example...
    copy /y ".env.example" ".env" >nul
    echo.
    echo ===========================================================
    echo IMPORTANT: Add at least ONE of the following to your new .env file:
    echo   OPENAI_API_KEY=...
    echo   ANTHROPIC_API_KEY=...
    echo   GEMINI_API_KEY=...
    echo.
    echo Document extraction, OCR and classification work without any
    echo AI key. AI summaries, risk analysis, Q^&A and comparison need
    echo at least one key.
    echo ===========================================================
    echo.
) else (
    echo [9/13] .env file already exists.
)

REM ---------------------------------------------------------------
REM 8. Start the server in its own window so logs stay visible.
REM ---------------------------------------------------------------
echo [10/13] Starting DocuSense AI server in a new window...
start "DocuSense AI - Server Logs" cmd /k "cd /d "%~dp0" && call venv\Scripts\activate.bat && uvicorn app:app --host 127.0.0.1 --port 8000 --reload"

REM ---------------------------------------------------------------
REM 9. Wait for the health endpoint to respond.
REM ---------------------------------------------------------------
echo [11/13] Waiting for the server to become ready...
set "READY=0"
for /l %%i in (1,1,30) do (
    if "!READY!"=="0" (
        curl -s -o nul -w "%%{http_code}" http://localhost:8000/api/health 2>nul | findstr /r "200" >nul
        if not errorlevel 1 (
            set "READY=1"
        ) else (
            timeout /t 1 /nobreak >nul
        )
    )
)

if "%READY%"=="0" (
    echo.
    echo WARNING: Could not confirm the server is ready after 30 seconds.
    echo Check the "DocuSense AI - Server Logs" window for errors.
    echo Continuing to try opening the browser anyway...
    echo.
)

REM ---------------------------------------------------------------
REM 10. Open the app in Chrome if available, otherwise the default browser.
REM ---------------------------------------------------------------
echo [12/13] Opening DocuSense AI in your browser...
set "CHROME_PATH="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME_PATH=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME_PATH=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" set "CHROME_PATH=%LocalAppData%\Google\Chrome\Application\chrome.exe"

if defined CHROME_PATH (
    start "" "%CHROME_PATH%" "http://localhost:8000"
) else (
    start "" "http://localhost:8000"
)

echo [13/13] Done. DocuSense AI is running at http://localhost:8000
echo.
echo Server logs are in the other window. Close that window (or press
echo Ctrl+C in it) to stop the server.
echo.
pause
endlocal
