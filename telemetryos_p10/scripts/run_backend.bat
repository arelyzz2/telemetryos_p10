@echo off
rem Inicia el backend desde la carpeta principal del proyecto (Windows).
cd /d "%~dp0.."
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
if "%TELEMETRY_HOST%"=="" set TELEMETRY_HOST=127.0.0.1
if "%TELEMETRY_PORT%"=="" set TELEMETRY_PORT=8000
python -m uvicorn backend.main:app --host %TELEMETRY_HOST% --port %TELEMETRY_PORT%
