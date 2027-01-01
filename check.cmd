@echo off
rem Run every check of the repository with the project venv. Extra arguments are
rem passed through:
rem   check.cmd            lint + pytest + generator checks + constants + 3 builds/2 smokes
rem   check.cmd --fast     only lint, the Python checks and the SPA typecheck/tests
rem   check.cmd --install  npm ci in every npm project first
setlocal
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0scripts\check.py" %*
exit /b %ERRORLEVEL%
