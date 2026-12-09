@echo off
title AnomalyGuard AI - Backend Server
echo ========================================================
echo   AnomalyGuard AI - Deep Learning Surveillance Server
echo ========================================================
echo.
cd /d "%~dp0backend"
echo Starting Flask API server on http://localhost:5000 ...
if exist "%~dp0venv\Scripts\python.exe" (
    "%~dp0venv\Scripts\python.exe" app.py
) else (
    py app.py
)
pause

