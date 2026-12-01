@echo off
rem Opens Explainer Studio in its own window (Chrome app mode: no address bar, no tabs).
rem The minimised black window is the engine; close it to stop. Edge is used if Chrome is missing.
set "URL=http://127.0.0.1:8797/"
curl.exe -s -m 1 %URL%api/queue >nul 2>&1 || start "Explainer Studio" /min python "%USERPROFILE%\.claude\skills\explainer\studio\server.py" --no-open
set /a n=0
:wait
curl.exe -s -m 1 %URL%api/queue >nul 2>&1 && goto open
set /a n+=1
if %n% geq 30 goto open
timeout /t 1 /nobreak >nul
goto wait
:open
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (start "" "%CHROME%" --app=%URL%) else (start "" msedge --app=%URL%)
