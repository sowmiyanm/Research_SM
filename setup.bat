@echo off
REM One-time setup on Windows. Double-click, or run:  setup.bat
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv %PY% -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip -q
.venv\Scripts\python -m pip install -r requirements.txt -q
echo.
echo Setup done. Next steps (first time only):
echo   1. run.bat monthly     (download ~2 years of prices, 40-70 min)
echo   2. run.bat results     (download the latest quarterly results, 15-30 min)
echo   3. run.bat doctor      (check everything is healthy)
echo Then every weekday evening:  run.bat
pause
