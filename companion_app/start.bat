@echo off
setlocal

rem Starts the two servers the editor needs and opens the page.
rem
rem Each server gets its own window, so its output is visible and Ctrl+C in
rem that window stops that server. A server already listening is left alone,
rem so running this twice does no harm.
rem
rem The backend runs without --reload. A change to Python takes effect when
rem its window is stopped and this is run again; the page says plainly when
rem the backend is not answering, and picks up on its own when it is.

set "APP=%~dp0"
set "REPO=%APP%.."
set "PY=%APP%.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo.
  echo   The Python environment is missing. Expected it at:
  echo     %PY%
  echo.
  echo   Make it with:
  echo     python -m venv companion_app\.venv
  echo     companion_app\.venv\Scripts\pip install fastapi uvicorn requests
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

rem Long enough for Vite to bind the port before the browser asks for it.
rem Called by full path: a shell with Git's tools ahead on PATH finds a
rem different timeout that does not take these arguments.
"%SystemRoot%\System32\timeout.exe" /t 4 /nobreak >nul
start "" "http://localhost:5173/"

echo.
echo   Open at http://localhost:5173/
echo   Close either window, or press Ctrl+C in it, to stop that server.
echo.
"%SystemRoot%\System32\timeout.exe" /t 3 /nobreak >nul
endlocal
