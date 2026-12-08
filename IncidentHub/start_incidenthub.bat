@echo off
title IncidentHub
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up IncidentHub - needs internet once, to download Python packages...
  py -3 -m venv .venv || python -m venv .venv || (echo Python 3.10+ is required. Install it from python.org and tick "Add to PATH". & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Package install failed. & pause & exit /b 1)
)
".venv\Scripts\python.exe" run.py
pause
