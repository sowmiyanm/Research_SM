@echo off
REM Windows launcher.  run.bat [daily|monthly|results|doctor]   (default: daily)
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% set PY=python
set MODE=%1
if "%MODE%"=="" set MODE=daily
if "%MODE%"=="daily"   %PY% main.py
if "%MODE%"=="monthly" %PY% main.py --mode monthly
if "%MODE%"=="results" (%PY% quarterly_results.py --backfill --force && %PY% quarterly_results.py --repair)
if "%MODE%"=="doctor"  %PY% doctor.py --online
for %%M in (daily monthly results doctor) do if "%MODE%"=="%%M" goto :eof
echo usage: run.bat [daily^|monthly^|results^|doctor]
exit /b 1
