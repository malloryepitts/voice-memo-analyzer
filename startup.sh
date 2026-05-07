#!/bin/bash
if ! command -v ffmpeg &> /dev/null; then
    echo "Installing ffmpeg..."
    apt-get update && apt-get install -y ffmpeg
fi
echo "Installing Python packages..."
pip install -r /home/site/wwwroot/requirements.txt
echo "Starting gunicorn..."
gunicorn --bind=0.0.0.0 --timeout 600 app:app
