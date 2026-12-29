@echo off
title Agent v2 - Local Assistant Server
cd /d "%~dp0"
set AGENT_HOST=localhost
set AGENT_PORT=8000
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Python virtual environment (.venv) not found.
  pause
  exit /b 1
)
echo Starting Agent v2 server on %AGENT_HOST%:%AGENT_PORT% ...
".venv\Scripts\python.exe" -c "import threading, time, webbrowser; threading.Thread(target=lambda: (time.sleep(2), webbrowser.open('http://' + 'localhost' + ':8000/dashboard')), daemon=True).start(); import agent.main; agent.main.run()"
