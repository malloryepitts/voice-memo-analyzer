#!/bin/bash
if ! command -v ffmpeg &> /dev/null; then
    echo "Installing ffmpeg..."
    apt-get update && apt-get install -y ffmpeg
    echo "ffmpeg installed"
else
    echo "ffmpeg already installed, skipping"
fi
echo "Starting gunicorn..."
gunicorn --bind=0.0.0.0 --timeout 600 app:app
