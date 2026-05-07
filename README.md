# Voice Memo Analyzer

A web app that takes a voice memo, transcribes it, analyzes the content for sentiment and key phrases, and reads back an AI-generated summary — all powered by Azure Cognitive Services.

---

## Architecture

```
Browser (index.html)
    │
    ▼
Flask App (app.py — port 5001)
    │
    ├── POST /process          Full pipeline
    ├── POST /transcribe       Speech-to-text only
    ├── POST /analyze          Text analysis only
    └── GET  /telemetry-summary  In-memory metrics
    │
    ├── Azure Speech Service      — STT (transcription) + TTS (summary audio)
    ├── Azure Language Service    — Sentiment, key phrases, named entities
    └── Azure Application Insights — OpenTelemetry metrics & traces
```

**Stack:** Python / Flask · Azure Cognitive Services · gunicorn · ffmpeg (audio conversion)

**Deployment:** Azure App Service (Free tier F1) via `startup.sh`

---

## Prerequisites

- Python 3.11+
- ffmpeg (`brew install ffmpeg` on macOS)
- An Azure account with the following resources provisioned (see below)

---

## Azure Resource Provisioning

Install the Azure CLI if you haven't already:

```bash
brew install azure-cli      # macOS
az login
```

### 1. Create a Resource Group

```bash
az group create \
  --name csc391-speech-rg \
  --location eastus2
```

### 2. Azure Speech Service

```bash
az cognitiveservices account create \
  --name csc391-speech-service \
  --resource-group csc391-speech-rg \
  --kind SpeechServices \
  --sku F0 \
  --location westus2 \
  --yes

# Get the key
az cognitiveservices account keys list \
  --name csc391-speech-service \
  --resource-group csc391-speech-rg \
  --query key1 -o tsv
```

### 3. Azure Language Service

```bash
az cognitiveservices account create \
  --name csc391-language-service \
  --resource-group csc391-speech-rg \
  --kind TextAnalytics \
  --sku F0 \
  --location westus2 \
  --yes

# Get the key and endpoint
az cognitiveservices account keys list \
  --name csc391-language-service \
  --resource-group csc391-speech-rg \
  --query key1 -o tsv

az cognitiveservices account show \
  --name csc391-language-service \
  --resource-group csc391-speech-rg \
  --query properties.endpoint -o tsv
```

### 4. Application Insights

```bash
az monitor app-insights component create \
  --app csc391-speech-insights \
  --resource-group csc391-speech-rg \
  --location eastus2

# Get the connection string
az monitor app-insights component show \
  --app csc391-speech-insights \
  --resource-group csc391-speech-rg \
  --query connectionString -o tsv
```

### 5. App Service (for deployment)

```bash
az appservice plan create \
  --name csc391-speech-plan \
  --resource-group csc391-speech-rg \
  --sku F1 \
  --is-linux

az webapp create \
  --name csc391-speech-pittsm22 \
  --resource-group csc391-speech-rg \
  --plan csc391-speech-plan \
  --runtime "PYTHON:3.11"

# Set startup command
az webapp config set \
  --name csc391-speech-pittsm22 \
  --resource-group csc391-speech-rg \
  --startup-file startup.sh
```

---

## Local Setup

```bash
# 1. Clone and enter the repo
git clone <repo-url>
cd voice-memo-analyzer

# 2. Create a virtual environment
python -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables
cp .env.example .env
# Fill in your Azure keys in .env

# 5. Run the app
python app.py
# → http://localhost:5001
```

### .env values needed

| Variable | Where to get it |
|---|---|
| `AZURE_SPEECH_KEY` | Step 2 above |
| `AZURE_SPEECH_REGION` | `westus2` |
| `AZURE_LANGUAGE_KEY` | Step 3 above |
| `AZURE_LANGUAGE_ENDPOINT` | Step 3 above |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Step 4 above |

---

## Deploying to Azure

```bash
# Push code to the App Service
az webapp up \
  --name csc391-speech-pittsm22 \
  --resource-group csc391-speech-rg \
  --runtime "PYTHON:3.11"

# Set environment variables on the App Service
az webapp config appsettings set \
  --name csc391-speech-pittsm22 \
  --resource-group csc391-speech-rg \
  --settings \
    AZURE_SPEECH_KEY="..." \
    AZURE_SPEECH_REGION="westus2" \
    AZURE_LANGUAGE_KEY="..." \
    AZURE_LANGUAGE_ENDPOINT="..." \
    APPLICATIONINSIGHTS_CONNECTION_STRING="..."
```

The `startup.sh` script handles ffmpeg installation and starts gunicorn automatically.

---

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Frontend UI |
| `/process` | POST | Full pipeline — audio file in, transcript + analysis + summary audio out |
| `/transcribe` | POST | Speech-to-text only |
| `/analyze` | POST | Text analysis only (JSON body: `{"text": "..."}`) |
| `/telemetry-summary` | GET | In-memory metrics (confidence, latency, sentiment breakdown) |
