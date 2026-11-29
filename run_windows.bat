@echo off
cd /d %~dp0
if not exist venv ( python -m venv venv )
call venv\Scripts\activate
python -m pip install --upgrade pip
if not exist venv\.installed (
  pip install torch
  pip install -r requirements.txt
  echo done > venv\.installed
)
python bot.py
pause
