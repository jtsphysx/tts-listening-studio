"""Unit tests for Web Server REST API and Base64 Verify.
"""

import os
import json
import base64
import threading
import urllib.request
import pytest
from http.server import HTTPServer
from web_server import TTSStudioRequestHandler, BASE_DIR
from tts_engine.audio_composer import AudioComposer
from tts_engine.base import SynthesisConfig


@pytest.fixture(scope="module")
def local_server():
    server = HTTPServer(("127.0.0.1", 0), TTSStudioRequestHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_api_voices(local_server):
    url = f"{local_server}/api/voices?engine=offline"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert "voices" in data
        assert len(data["voices"]) > 0


def test_api_synthesize(local_server):
    url = f"{local_server}/api/synthesize"
    payload = json.dumps({
        "text": "Runway clear.",
        "engine": "offline",
        "word_pause_ms": 100
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("success") is True
        assert "audio_url" in data
        assert data.get("word_count") == 2


def test_api_verify_base64(local_server, tmp_path):
    # Synthesize test audio
    composer = AudioComposer()
    wav_path = str(tmp_path / "b64_test.wav")
    composer.compose_speech("Landing gear.", wav_path, SynthesisConfig(audio_format="wav"))

    with open(wav_path, "rb") as f:
        b64_audio = base64.b64encode(f.read()).decode("utf-8")

    url = f"{local_server}/api/verify"
    payload = json.dumps({
        "audio_base64": b64_audio,
        "filename": "test_b64.wav",
        "reference_text": "Landing gear.",
        "model": "tiny"
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert "transcription" in data
        assert data.get("wer") is not None
        assert "audio_url" in data


def test_api_ssml_parse(local_server):
    ssml_sample = """<speak>
  <voice name="en-US-GuyNeural">
    <prosody rate="0.80">
      1. <break time="1s"/> What is the flight altitude? <break time="5s"/>
      2. <break time="1s"/> Runway is clear. <break time="5s"/>
    </prosody>
  </voice>
</speak>"""
    url = f"{local_server}/api/ssml/parse"
    payload = json.dumps({"ssml": ssml_sample}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("success") is True
        assert data.get("total_questions") == 2
        assert len(data.get("questions")) == 2
        assert data.get("questions")[0]["index"] == 1
        assert "What is the flight altitude" in data.get("questions")[0]["clean_text"]
