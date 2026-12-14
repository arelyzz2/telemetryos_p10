@echo off
rem Uso: scripts\run_agent.bat http://IP_DEL_BACKEND:8000 [intervalo_segundos]
cd /d "%~dp0.."
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
set SERVER=%1
if "%SERVER%"=="" set SERVER=http://127.0.0.1:8000
set INTERVAL=%2
if "%INTERVAL%"=="" set INTERVAL=5
python agent\agent.py --server %SERVER% --interval %INTERVAL%
