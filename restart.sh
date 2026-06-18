#!/bin/bash
PID=$(lsof -ti:7860 2>/dev/null)
if [ -n "$PID" ]; then
  echo "Killing old process on port 7860 (PID $PID)..."
  kill "$PID"
  sleep 1
fi
echo "Starting PatentPreOne on port 7860 (background)..."
nohup python3 app.py > app.log 2>&1 &
echo "PID: $!"
