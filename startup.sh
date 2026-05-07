#!/bin/bash
set -e
echo "=== Starting startup.sh ==="
apt-get update && apt-get install -y ffmpeg
echo "=== ffmpeg installed ==="
echo "=== Testing Python imports ==="
python -c "import azure.cognitiveservices.speech as s; print('Speech SDK OK')"
python -c "from azure.monitor.opentelemetry import configure_azure_monitor; print('OpenTelemetry OK')"
echo "=== Starting gunicorn ==="
gunicorn --bind=0.0.0.0 --timeout 600 app:app
