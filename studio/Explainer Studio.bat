@echo off
rem Opens Explainer Studio in its own window (Chrome app mode: no address bar, no tabs).
rem The engine runs hidden (pythonw) and stops by itself once the Studio window is closed and no
rem export, voice or post is still running (server.py --close-with-window). Its output goes to
rem %USERPROFILE%\.explainer\studio.log. Edge is used if Chrome is missing.
set "URL=http://127.0.0.1:8797/"
curl.exe -s -m 1 %URL%api/queue >nul 2>&1 || start "" pythonw "%USERPROFILE%\.claude\skills\explainer\studio\server.py" --no-open --close-with-window
set /a n=0
:wait
curl.exe -s -m 1 %URL%api/queue >nul 2>&1 && goto open
set /a n+=1
if %n% geq 30 goto open
timeout /t 1 /nobreak >nul
goto wait
:open
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (start "" "%CHROME%" --start-maximized --app=%URL%) else (start "" msedge --start-maximized --app=%URL%)
rem Chrome ignores --start-maximized when it is already running: maximise the window ourselves
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%USERPROFILE%\.claude\skills\explainer\studio\maximize.ps1"
