@echo off
rem Start the FretFlow hub with the project venv. Extra arguments are passed through:
rem   run.cmd             API + built SPA on :8000 (autoreload)
rem   run.cmd --dev       API on :8000 (autoreload) + Vite dev server on :5173
rem   run.cmd --api-only  JSON API only
rem   run.cmd --no-reload single process, no autoreload
setlocal
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0scripts\run.py" %*
exit /b %ERRORLEVEL%
