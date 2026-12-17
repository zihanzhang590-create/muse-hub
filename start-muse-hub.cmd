@echo off
setlocal
cd /d "%~dp0"
if not defined MUSE2API_DIR set "MUSE2API_DIR=%~dp0vendor\museAPI-video\upstream\muse2api"
netstat -ano | findstr /C:"127.0.0.1:18610" | findstr /C:"LISTENING" >nul
if not errorlevel 1 goto hub
if not exist "%MUSE2API_DIR%\.venv\Scripts\python.exe" goto hub
start "muse2api" /min /D "%MUSE2API_DIR%" cmd /c ".venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610 >> muse2api.log 2>&1"
:hub
python muse_hub.py serve --port 8790
