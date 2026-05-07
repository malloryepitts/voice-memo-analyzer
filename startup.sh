#!/bin/bash
apt-get update && apt-get install -y ffmpeg 2>&1 | tee /home/LogFiles/startup_output.log
python -c "import azure.cognitiveservices.speech as s; print('Speech SDK OK')" 2>&1 | tee -a /home/LogFiles/startup_output.log || echo "SPEECH SDK FAILED" | tee -a /home/LogFiles/startup_output.log
gunicorn --bind=0.0.0.0 --timeout 600 app:app 2>&1 | tee -a /home/LogFiles/startup_output.log
