#!/bin/bash
# Keeps the bot running: restarts it automatically if it ever crashes.
cd "$(dirname "$0")"
while true; do
  python bot.py
  echo "[$(date +%T)] bot stopped - restarting in 5 s"
  sleep 5
done
