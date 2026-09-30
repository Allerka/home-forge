@echo off
setlocal

rem Starts the two servers the editor needs and opens the page.
rem
rem Each server gets its own window, so its output is visible and Ctrl+C in
rem that window stops that server. A server already listening is left alone,
rem so running this twice does no harm.
rem
rem The backend does not reload itself. uvicorn's --reload was tried here and
rem hangs on Windows: the reloader kills its worker, fails to start a new one,
rem and the old worker goes on serving the code it was started with. The page
rem says when the backend is running something older than the files on disk.

set "APP=%~dp0"
rem Normalised, not "%APP%..": a path carrying a `..` component is watched
rem literally by the reloader, and the change events that arrive are absolute,
rem so nothing ever matched and the reload never fired.
pushd "%~dp0.."
set "REPO=%CD%"
popd
set "PY=%APP%.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo.
  echo   The Python environment is missing. Expected it at:
  echo     %PY%
  echo.
  echo   Make it with:
  echo     python -m venv companion_app\.venv
  echo     companion_app\.venv\Scripts\pip install -r companion_app\requirements.txt
  echo.
  pause
  exit /b 1
)

if not exist "%APP%web\node_modules" (
  echo.
  echo   The web app's dependencies are missing. Install them with:
  echo     npm install --prefix companion_app\web
  echo.
  pause
  exit /b 1
)

set "QUIET="
if /i "%~1"=="/nobrowser" set "QUIET=1"
if /i "%~1"=="-nobrowser" set "QUIET=1"
if /i "%~1"=="--no-browser" set "QUIET=1"
if /i "%~1"=="/?" goto :usage
if /i "%~1"=="-h" goto :usage
if /i "%~1"=="--help" goto :usage
if not "%~1"=="" if not defined QUIET goto :usage

set "API_UP="
set "WEB_UP="
netstat -ano | findstr LISTENING | findstr ":8766" >nul 2>&1 && set "API_UP=1"
netstat -ano | findstr LISTENING | findstr ":5173" >nul 2>&1 && set "WEB_UP=1"

if defined API_UP (
  echo   The backend is already listening on 8766. Leaving it alone.
) else (
  echo   Starting the backend on 8766...
  start "Meridia backend  (8766)" /d "%REPO%" cmd /k ""%PY%" -m uvicorn api.main:app --host 127.0.0.1 --port 8766 --app-dir companion_app"
)

if defined WEB_UP (
  echo   The editor is already listening on 5173. Leaving it alone.
) else (
  echo   Starting the editor on 5173...
  start "Meridia editor   (5173)" /d "%REPO%" cmd /k "npm run dev --prefix companion_app/web"
)

rem A tab is worth opening when the editor was not running, and a nuisance
rem when it was: restarting the backend alone is the common reason to run this,
rem and the page is already in front of you. /nobrowser says never.
if defined QUIET (
  echo   Leaving the browser alone, as asked.
) else if defined WEB_UP (
  echo   The editor was already up, so no new tab.
) else (
  rem Long enough for Vite to bind the port before the browser asks for it.
  rem ping rather than timeout.exe: timeout refuses to run at all when
  rem stdin is redirected, which is how this is launched from a tool
  rem rather than a console, and it skipped the wait instead of taking it.
  ping -n 5 127.0.0.1 >nul 2>&1
  start "" "http://localhost:5173/"
)

echo.
echo   Open at http://localhost:5173/
echo   Close either window, or press Ctrl+C in it, to stop that server.
echo.
ping -n 4 127.0.0.1 >nul 2>&1
endlocal
exit /b 0

:usage
echo.
echo   start.bat [/nobrowser]
echo.
echo   Starts whichever of the two servers is not already running, each in
echo   its own window, and opens the editor if it was not already up.
echo.
echo     /nobrowser   never open a tab, however the servers were found
echo.
endlocal
exit /b 1
