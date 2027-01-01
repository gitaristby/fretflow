@echo off
rem Start the FretFlow hub as a tray icon without a console window. Extra
rem arguments are passed through to scripts/run.py:
rem   run-tray.cmd             API + built SPA on :8000 (logs window in the tray)
rem   run-tray.cmd --port 8001 alternate API port
rem   run-tray.cmd --dev       API on :8000 + Vite dev server on :5173
setlocal
set "PY=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
start "" /D "%~dp0" "%PY%" "%~dp0scripts\tray.py" %*
exit /b %ERRORLEVEL%
