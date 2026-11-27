@echo off
setlocal
set "AIS_PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\pythonw.exe"
if exist "%AIS_PY%" (
    start "" "%AIS_PY%" "%~dp0CampusAIS_Show\show.py"
    exit /b 0
)
where py >nul 2>nul
if errorlevel 1 goto missing
py -3.14 "%~dp0CampusAIS_Show\show.py"
if not errorlevel 1 exit /b 0
:missing
echo CampusAIS requires Windows x64, Python 3.14 x64 with tkinter and the 64-bit Access ODBC driver.
pause
exit /b 1

