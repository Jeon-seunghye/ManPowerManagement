@echo off
setlocal EnableExtensions
title PCN Manpower
cd /d "%~dp0"

rem ==================================================================
rem  PCN Manpower launcher - just double-click this file.
rem
rem  - Runs the FastAPI backend and the Vite frontend in this one window.
rem  - Installs packages on the first run, and again only when
rem    requirements.txt or package.json has changed.
rem  - To stop: close this window, or press Ctrl+C.
rem  - To skip opening the browser: run.bat --no-browser
rem
rem  NOTE: keep this file ASCII-only. cmd.exe misreads batch files that
rem  contain Korean text saved as UTF-8 and can run half a line as a
rem  command.
rem ==================================================================

rem The code defaults to /workspace/data, which on Windows would create a
rem brand-new empty database elsewhere. Point it at this folder's data.
if not defined APP_DB_PATH set "APP_DB_PATH=%~dp0data\app.db"
if not defined BOOTSTRAP_ADMIN_PATH set "BOOTSTRAP_ADMIN_PATH=%~dp0data\.bootstrap-admin"

set "OPEN_FLAG=--open"
if /i "%~1"=="--no-browser" set "OPEN_FLAG="

rem ---------- 1. Check Python and Node.js ----------
set "PY=python"
python --version >nul 2>nul && goto :python_ok
set "PY=py -3"
py -3 --version >nul 2>nul && goto :python_ok
echo [ERROR] Python was not found.
echo         Install it from https://www.python.org/downloads/ and run this again.
goto :fail

:python_ok
call npm --version >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js was not found.
    echo         Install the LTS version from https://nodejs.org/ and run this again.
    goto :fail
)

rem ---------- 2. Already running? ----------
netstat -ano -p TCP | findstr /R /C:":8000 .*LISTENING" >nul
if not errorlevel 1 (
    echo [ERROR] Port 8000 is already in use.
    echo         If PCN Manpower is already running, close that window first and run this again.
    goto :fail
)

rem ---------- 3. Prepare packages ----------
".venv\Scripts\python.exe" --version >nul 2>nul
if errorlevel 1 (
    echo [SETUP] Creating the Python virtual environment...
    %PY% -m venv --clear .venv
    if errorlevel 1 goto :fail_setup
)

fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 (
    echo [SETUP] Installing backend packages...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto :fail_setup
    copy /y requirements.txt ".venv\requirements.installed" >nul
)

set "NEED_NPM="
if not exist "node_modules\.bin\vite.cmd" set "NEED_NPM=1"
fc /b package.json "node_modules\.package.installed" >nul 2>nul
if errorlevel 1 set "NEED_NPM=1"
if defined NEED_NPM (
    echo [SETUP] Installing frontend packages. The first time can take a few minutes...
    call npm install --no-fund --no-audit
    if errorlevel 1 goto :fail_setup
    copy /y package.json "node_modules\.package.installed" >nul
)

rem Settings such as the NVIDIA API key live in .env, which is not uploaded to Git.
if not exist ".env" if exist ".env.example" copy /y ".env.example" ".env" >nul

rem ---------- 4. Start the backend ----------
echo [START] Starting the backend server...
rem A program launched with "start /b" ignores Ctrl+C, so switch it back on
rem before running uvicorn. That way Ctrl+C stops the backend too.
start "" /b ".venv\Scripts\python.exe" -c "import ctypes, uvicorn; ctypes.windll.kernel32.SetConsoleCtrlHandler(None, 0); uvicorn.run('backend.main:app', host='127.0.0.1', port=8000, access_log=False)"

set /a TRIES=0
:wait_backend
curl -s -f -o nul --noproxy "*" --max-time 2 http://127.0.0.1:8000/api/health && goto :backend_ready
set /a TRIES+=1
if %TRIES% geq 40 goto :backend_timeout
ping -n 2 127.0.0.1 >nul
goto :wait_backend

:backend_ready
rem Remember the backend's PID so that only the one started here is stopped later.
set "BACKEND_PID="
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /R /C:":8000 .*LISTENING"') do set "BACKEND_PID=%%P"

rem ---------- 5. Start the frontend ----------
echo.
echo  ------------------------------------------------------------
echo    PCN Manpower is running.
echo    Your browser opens automatically. If it does not,
echo    open the Local address shown below.
echo    To stop: close this window, or press Ctrl+C.
echo  ------------------------------------------------------------
echo.
call npm run dev -- %OPEN_FLAG%
set "EXIT_CODE=%errorlevel%"

rem ---------- 6. Clean up ----------
if defined BACKEND_PID taskkill /PID %BACKEND_PID% /T /F >nul 2>nul
echo.
echo Servers stopped.
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%

:backend_timeout
echo.
echo [ERROR] The backend server did not start. Check the error messages above.
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /R /C:":8000 .*LISTENING"') do taskkill /PID %%P /T /F >nul 2>nul
goto :fail

:fail_setup
echo.
echo [ERROR] Package setup failed. Check the messages above.

:fail
echo.
pause
exit /b 1
