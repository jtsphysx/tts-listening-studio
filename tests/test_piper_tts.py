"""Unit and integration tests for Piper Neural Offline TTS Engine.
"""

import os
import json
import urllib.request
import pytest
from tts_engine.piper_tts import PiperTTS
from tts_engine.audio_composer import AudioComposer
from tts_engine.ssml_processor import SSMLProcessor, raw_questions_to_ssml
from tts_engine.base import SynthesisConfig


def test_piper_voices_discovery():
    provider = PiperTTS()
    voices = provider.get_voices()
    assert len(voices) >= 3
    voice_ids = [v.id for v in voices]
    assert "en_US-ryan-medium" in voice_ids
    assert "en_US-lessac-medium" in voice_ids
    assert "tr_TR-dfki-medium" in voice_ids
    assert all(v.is_offline for v in voices)


def test_piper_synthesis_to_wav(tmp_path):
    provider = PiperTTS()
    if not provider.is_available():
        pytest.skip("Piper environment not found on machine")

    out_wav = str(tmp_path / "piper_test.wav")
    config = SynthesisConfig(engine_name="piper", voice="en_US-ryan-medium")

    res_path = provider.synthesize_to_wav("Cleared for takeoff runway 24.", out_wav, config)
    assert os.path.exists(res_path)
    assert os.path.getsize(res_path) > 1000


def test_piper_empty_text_error(tmp_path):
    provider = PiperTTS()
    out_wav = str(tmp_path / "empty_piper.wav")
    config = SynthesisConfig(engine_name="piper")

    with pytest.raises(ValueError):
        provider.synthesize_to_wav("   ", out_wav, config)


def test_audio_composer_with_piper(tmp_path):
    composer = AudioComposer()
    if not composer.piper_provider.is_available():
        pytest.skip("Piper environment not found on machine")

    out_mp3 = str(tmp_path / "composer_piper.mp3")
    config = SynthesisConfig(
        engine_name="piper",
        voice="en_US-lessac-medium",
        word_pause_ms=0,
        sentence_pause_ms=400,
        audio_format="mp3"
    )
    res_path, duration_ms, word_count = composer.compose_speech(
        "Flight one zero two is on final approach.",
        out_mp3,
        config
    )
    assert os.path.exists(res_path)
    assert duration_ms > 0
    assert word_count > 0


def test_ssml_processor_with_piper_multivoice(tmp_path):
    processor = SSMLProcessor()
    if not processor.piper_provider.is_available():
        pytest.skip("Piper environment not found on machine")

    raw_text = "1. he is young **she is beautiful** *they are old*"
    ssml = raw_questions_to_ssml(
        raw_text=raw_text,
        prosody_rate="0.95",
        intro_break="500ms",
        answer_break_sec=2.0,
        inter_voice_break="500ms",
        voice1="en_US-ryan-medium",
        voice2="en_US-lessac-medium",
        voice3="tr_TR-dfki-medium"
    )

    assert "en_US-ryan-medium" in ssml
    assert "en_US-lessac-medium" in ssml
    assert "tr_TR-dfki-medium" in ssml

    out_dir = str(tmp_path / "piper_ssml_out")
    cfg = SynthesisConfig(engine_name="piper", rate=175, audio_format="mp3")
    result = processor.synthesize_ssml(
        ssml_text=ssml,
        output_dir=out_dir,
        config=cfg,
        create_master=True,
        create_zip=True
    )

    assert result["success"] is True
    assert result["total_questions"] == 1
    assert os.path.exists(result["master_path"])
    assert os.path.exists(result["zip_path"])
    assert len(result["questions"]) == 1
    assert os.path.exists(result["questions"][0]["audio_path"])


def test_web_api_voices_piper(local_server):
    url = f"{local_server}/api/voices?engine=piper"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("engine") == "piper"
        assert "voices" in data
        assert len(data["voices"]) >= 3
        v_ids = [v["id"] for v in data["voices"]]
        assert "en_US-ryan-medium" in v_ids
        assert "en_US-lessac-medium" in v_ids
        assert "tr_TR-dfki-medium" in v_ids


def test_piper_turkish_synthesis(tmp_path):
    provider = PiperTTS()
    if not provider.is_available():
        pytest.skip("Piper environment not found on machine")

    out_wav = str(tmp_path / "turkish_piper.wav")
    config = SynthesisConfig(engine_name="piper", voice="tr_TR-dfki-medium")

    res_path = provider.synthesize_to_wav("Türkçe dinleme ve telaffuz testi başarıyla tamamlandı.", out_wav, config)
    assert os.path.exists(res_path)
    assert os.path.getsize(res_path) > 1000


def test_ssml_edge_voices_mapped_to_piper(tmp_path):
    """Ensure SSML generated with Edge voices properly remaps Voice 3 to DFKI (not RyanNeural download error)."""
    processor = SSMLProcessor()
    if not processor.piper_provider.is_available():
        pytest.skip("Piper environment not found on machine")

    # Raw questions converted with Edge default voices
    raw_text = "1. First sentence **Second sentence** *Third sentence*"
    ssml = raw_questions_to_ssml(
        raw_text=raw_text,
        voice1="en-US-GuyNeural",
        voice2="en-US-JennyNeural",
        voice3="en-GB-RyanNeural"
    )

    out_dir = str(tmp_path / "remapped_piper_out")
    cfg = SynthesisConfig(engine_name="piper", rate=175, audio_format="mp3")
    result = processor.synthesize_ssml(
        ssml_text=ssml,
        output_dir=out_dir,
        config=cfg,
        create_master=True,
        create_zip=False
    )
    assert result["success"] is True
    assert result["total_questions"] == 1
    assert os.path.exists(result["master_path"])
