# app.py — Application Insights MUST be initialized first
from dotenv import load_dotenv
load_dotenv()

from telemetry import init_telemetry
init_telemetry()

from flask import Flask, request, jsonify
import os
import time
import threading
import azure.cognitiveservices.speech as speechsdk
from azure.ai.textanalytics import TextAnalyticsClient
from azure.core.credentials import AzureKeyCredential
from opentelemetry import trace, metrics

app = Flask(__name__)

from flask import send_from_directory

@app.route("/")
def index():
    return send_from_directory("static", "index.html")

# Azure clients
speech_key = os.environ.get("AZURE_SPEECH_KEY")
speech_region = os.environ.get("AZURE_SPEECH_REGION")
language_key = os.environ.get("AZURE_LANGUAGE_KEY")
language_endpoint = os.environ.get("AZURE_LANGUAGE_ENDPOINT")

language_client = TextAnalyticsClient(
    endpoint=language_endpoint,
    credential=AzureKeyCredential(language_key)
)

def convert_to_wav(input_path):
    from pydub import AudioSegment
    wav_path = input_path.rsplit(".", 1)[0] + "_converted.wav"
    audio = AudioSegment.from_file(input_path)
    audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
    audio.export(wav_path, format="wav")
    return wav_path

def transcribe(audio_path):
    ext = audio_path.rsplit(".", 1)[-1].lower()
    converted_path = None
    if ext != "wav":
        converted_path = convert_to_wav(audio_path)
        audio_path = converted_path

    speech_config = speechsdk.SpeechConfig(subscription=speech_key, region=speech_region)
    speech_config.request_word_level_timestamps()
    audio_config = speechsdk.audio.AudioConfig(filename=audio_path)
    recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, audio_config=audio_config)

    done = threading.Event()
    result_holder = {"transcript": "", "language": "en-US", "confidence": 0.95, "duration_seconds": 0.0, "words": []}

    def recognized_cb(evt):
        result = evt.result
        print(f"DEBUG recognized: {result.reason} text: {result.text}")
        if result.reason == speechsdk.ResultReason.RecognizedSpeech:
            result_holder["transcript"] += " " + result.text
            result_holder["transcript"] = result_holder["transcript"].strip()
        

    def canceled_cb(evt):
        details = evt.result.cancellation_details
        print(f"DEBUG canceled: {details.reason}")
        if details.reason == speechsdk.CancellationReason.Error:
            result_holder["error"] = str(details.error_details)
        done.set()

    def session_stopped_cb(evt):
        print(f"DEBUG session stopped")
        done.set()

    recognizer.recognized.connect(recognized_cb)
    recognizer.canceled.connect(canceled_cb)
    recognizer.session_stopped.connect(session_stopped_cb)
    recognizer.start_continuous_recognition()
    done.wait(timeout=60)
    recognizer.stop_continuous_recognition()
    if converted_path and os.path.exists(converted_path):
        os.remove(converted_path)

    if "error" in result_holder:
        raise Exception(result_holder["error"])
    if not result_holder["transcript"]:
        raise Exception("No speech recognized")
    return result_holder
# POST /transcribe endpoint
@app.route("/transcribe", methods=["POST"])
def transcribe_endpoint():
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400
    
    audio_file = request.files["audio"]
    allowed = {"wav", "mp3", "ogg", "m4a", "webm"}
    ext = audio_file.filename.rsplit(".", 1)[-1].lower()
    if ext not in allowed:
        return jsonify({"error": f"Unsupported format: {ext}"}), 415

    os.makedirs("temp_audio", exist_ok=True)
    temp_path = f"temp_audio/temp_{int(time.time())}.{ext}"
    audio_file.save(temp_path)

    try:
        result = transcribe(temp_path)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
            
# Language analysis function
def analyze(text):
    documents = [text]
    
    key_phrases_result = language_client.extract_key_phrases(documents)
    entities_result = language_client.recognize_entities(documents)
    sentiment_result = language_client.analyze_sentiment(documents)
    linked_entities_result = language_client.recognize_linked_entities(documents)

    key_phrases = key_phrases_result[0].key_phrases if not key_phrases_result[0].is_error else []
    
    entities = []
    if not entities_result[0].is_error:
        for entity in entities_result[0].entities:
            entities.append({
                "text": entity.text,
                "category": entity.category,
                "confidence": entity.confidence_score
            })

    sentiment = {}
    if not sentiment_result[0].is_error:
        sentiment = {
            "label": sentiment_result[0].sentiment,
            "score": sentiment_result[0].confidence_scores.__dict__
        }

    linked_entities = []
    if not linked_entities_result[0].is_error:
        for entity in linked_entities_result[0].entities:
            linked_entities.append({
                "name": entity.name,
                "url": entity.url
            })

    return {
        "key_phrases": key_phrases,
        "entities": entities,
        "sentiment": sentiment,
        "linked_entities": linked_entities
    }

# POST /analyze endpoint
@app.route("/analyze", methods=["POST"])
def analyze_endpoint():
    data = request.get_json()
    if not data or "text" not in data:
        return jsonify({"error": "No text provided"}), 400
    try:
        result = analyze(data["text"])
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# TTS function
def synthesize(summary_text, voice="en-US-JennyNeural"):
    speech_config = speechsdk.SpeechConfig(subscription=speech_key, region=speech_region)
    speech_config.set_speech_synthesis_output_format(
        speechsdk.SpeechSynthesisOutputFormat.Audio16Khz32KBitRateMonoMp3
    )
    speech_config.speech_synthesis_voice_name = voice
    synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=None)
    result = synthesizer.speak_text_async(summary_text).get()
    if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
        import base64
        audio_b64 = base64.b64encode(result.audio_data).decode("utf-8")
        return {"audio_base64": audio_b64, "char_count": len(summary_text)}
    else:
        raise Exception("TTS synthesis failed")

def build_summary(lang_result):
    phrases = lang_result["key_phrases"][:3]
    sentiment = lang_result["sentiment"].get("label", "neutral")
    entities = lang_result["entities"]
    people = sum(1 for e in entities if e["category"] == "Person")
    orgs = sum(1 for e in entities if e["category"] == "Organization")
    dates = sum(1 for e in entities if e["category"] == "DateTime")
    phrase_str = ", ".join(phrases) if phrases else "no key topics"
    summary = f"Your memo mentions {len(phrases)} key topics: {phrase_str}. "
    summary += f"The overall tone is {sentiment}. "
    summary += f"I detected {people} people, {orgs} organizations, and {dates} dates."
    return summary

# Telemetry setup
tracer = trace.get_tracer("memo-analyzer")
meter = metrics.get_meter("memo-analyzer")
stt_confidence_gauge = meter.create_gauge("stt_confidence")
stt_duration_gauge = meter.create_gauge("stt_duration_seconds")
stt_word_count_gauge = meter.create_gauge("stt_word_count")
entity_count_gauge = meter.create_gauge("language_entity_count")
keyphrase_count_gauge = meter.create_gauge("language_keyphrase_count")
sentiment_gauge = meter.create_gauge("language_sentiment")
tts_char_count_gauge = meter.create_gauge("tts_char_count")
stage_stt_hist = meter.create_histogram("stage_stt_ms")
stage_language_hist = meter.create_histogram("stage_language_ms")
stage_tts_hist = meter.create_histogram("stage_tts_ms")

# In-memory session log
session_log = []

def emit_pipeline_metrics(stt_result, lang_result, tts_result, stage_timings, audio_format):
    attrs = {"audio_format": audio_format, "language": stt_result.get("language", "en-US")}
    stt_confidence_gauge.set(stt_result.get("confidence", 0), attrs)
    stt_duration_gauge.set(stt_result.get("duration_seconds", 0), attrs)
    stt_word_count_gauge.set(len(stt_result.get("transcript", "").split()), attrs)
    entity_count_gauge.set(len(lang_result.get("entities", [])), attrs)
    keyphrase_count_gauge.set(len(lang_result.get("key_phrases", [])), attrs)
    sentiment_map = {"positive": 1.0, "neutral": 0.0, "negative": -1.0}
    sentiment_gauge.set(sentiment_map.get(lang_result.get("sentiment", {}).get("label", "neutral"), 0.0), attrs)
    tts_char_count_gauge.set(tts_result.get("char_count", 0), attrs)
    stage_stt_hist.record(stage_timings["stt_ms"], attrs)
    stage_language_hist.record(stage_timings["language_ms"], attrs)
    stage_tts_hist.record(stage_timings["tts_ms"], attrs)

# POST /process endpoint
@app.route("/process", methods=["POST"])
def process():
    print(f"DEBUG received file: {request.files}")
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    ext = audio_file.filename.rsplit(".", 1)[-1].lower()
    print(f"DEBUG ext: {ext}")
    if ext not in {"wav", "mp3", "ogg", "m4a", "webm"}:
        return jsonify({"error": f"Unsupported format: {ext}"}), 415

    os.makedirs("temp_audio", exist_ok=True)
    temp_path = f"temp_audio/temp_{int(time.time())}.{ext}"
    audio_file.save(temp_path)

    try:
        with tracer.start_as_current_span("pipeline.process") as root_span:
            root_span.set_attribute("audio.format", ext)

            # Stage 1 - Speech to Text
            with tracer.start_as_current_span("stage.speech_to_text") as stt_span:
                t0 = time.perf_counter()
                stt_result = transcribe(temp_path)
                stt_ms = (time.perf_counter() - t0) * 1000
                stt_span.set_attribute("stt.confidence", stt_result.get("confidence", 0))
                stt_span.set_attribute("stt.word_count", len(stt_result.get("transcript", "").split()))
                stt_span.set_attribute("duration_ms", stt_ms)

            # Stage 2 - Language Analysis
            with tracer.start_as_current_span("stage.language_analysis") as lang_span:
                t0 = time.perf_counter()
                lang_result = analyze(stt_result["transcript"])
                lang_ms = (time.perf_counter() - t0) * 1000
                lang_span.set_attribute("entity_count", len(lang_result.get("entities", [])))
                lang_span.set_attribute("sentiment", lang_result.get("sentiment", {}).get("label", "neutral"))
                lang_span.set_attribute("duration_ms", lang_ms)

            # Stage 3 - Text to Speech
            with tracer.start_as_current_span("stage.text_to_speech") as tts_span:
                t0 = time.perf_counter()
                summary = build_summary(lang_result)
                voice = request.form.get("voice", "en-US-JennyNeural")
                tts_result = synthesize(summary, voice=voice)
                tts_ms = (time.perf_counter() - t0) * 1000
                tts_span.set_attribute("char_count", len(summary))
                tts_span.set_attribute("duration_ms", tts_ms)

            stage_timings = {"stt_ms": stt_ms, "language_ms": lang_ms, "tts_ms": tts_ms}
            emit_pipeline_metrics(stt_result, lang_result, tts_result, stage_timings, ext)

            session_log.append({
                "confidence": stt_result.get("confidence", 0),
                "language": stt_result.get("language", "en-US"),
                "entity_count": len(lang_result.get("entities", [])),
                "sentiment": lang_result.get("sentiment", {}).get("label", "neutral"),
                "stt_ms": stt_ms,
                "language_ms": lang_ms,
                "tts_ms": tts_ms,
            })

            return jsonify({**stt_result, **lang_result, **tts_result, "summary": summary})

    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

# GET /telemetry-summary endpoint
@app.route("/telemetry-summary", methods=["GET"])
def telemetry_summary():
    if not session_log:
        return jsonify({"message": "No calls yet"})
    import statistics
    confidences = [e["confidence"] for e in session_log]
    return jsonify({
        "total_calls": len(session_log),
        "avg_confidence": round(statistics.mean(confidences), 3),
        "min_confidence": round(min(confidences), 3),
        "p95_stt_ms": round(sorted([e["stt_ms"] for e in session_log])[int(len(session_log) * 0.95) - 1], 1),
        "sentiment_breakdown": {
            s: sum(1 for e in session_log if e["sentiment"] == s)
            for s in ["positive", "neutral", "negative"]
        },
        "calls": session_log[-10:]
    })

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=5001, debug=True)