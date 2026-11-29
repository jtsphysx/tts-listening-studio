"""Unit tests for AudioComposer and Pause Tag Parsing.
"""

import os
import pytest
from pydub import AudioSegment
from tts_engine.audio_composer import parse_pause_tag, trim_edge_silence, AudioComposer
from tts_engine.base import SynthesisConfig


def test_parse_pause_tag():
    assert parse_pause_tag("[pause:300ms]") == 300
    assert parse_pause_tag("[pause:500]") == 500
    assert parse_pause_tag("[silence:1.5s]") == 1500
    assert parse_pause_tag("[gap:2s]") == 2000
    assert parse_pause_tag("[invalid_tag]") == 500


def test_trim_edge_silence():
    # 500ms silence + 200ms tone + 500ms silence
    silence = AudioSegment.silent(duration=500, frame_rate=22050)
    # Generate 440Hz tone
    import math, struct
    sample_rate = 22050
    duration_sec = 0.2
    n_samples = int(sample_rate * duration_sec)
    raw = b"".join(struct.pack('<h', int(16000 * math.sin(2 * math.pi * 440 * i / sample_rate))) for i in range(n_samples))
    tone = AudioSegment(data=raw, sample_width=2, frame_rate=sample_rate, channels=1)

    padded = silence + tone + silence
    assert len(padded) == 1200
    trimmed = trim_edge_silence(padded)
    # Trimmed should be significantly shorter than 1200ms
    assert len(trimmed) < 400


def test_word_pause_increases_duration(tmp_path):
    composer = AudioComposer()
    out_natural = str(tmp_path / "natural.wav")
    out_paused = str(tmp_path / "paused.wav")

    text = "Landing checklist completed."

    # Natural (0 ms word pause)
    config_natural = SynthesisConfig(engine_name="offline", word_pause_ms=0, audio_format="wav")
    _, dur_natural, words = composer.compose_speech(text, out_natural, config_natural)

    # Word pause of 500 ms between words (2 gaps = ~1000ms extra)
    config_paused = SynthesisConfig(engine_name="offline", word_pause_ms=500, audio_format="wav")
    _, dur_paused, _ = composer.compose_speech(text, out_paused, config_paused)

    assert os.path.exists(out_natural)
    assert os.path.exists(out_paused)
    assert words == 3
    assert dur_paused > dur_natural + 600  # at least 600ms longer


def test_pause_tag_with_word_pause(tmp_path):
    composer = AudioComposer()
    out_path = str(tmp_path / "tag_test.wav")
    text = "Landing [pause:800ms] gear."
    config = SynthesisConfig(engine_name="offline", word_pause_ms=200, audio_format="wav")

    path, dur, words = composer.compose_speech(text, out_path, config)
    assert os.path.exists(path)
    assert words == 2
    # The pause should include the 800ms tag
    assert dur > 1000


def test_punctuation_and_quote_cleaning(tmp_path):
    composer = AudioComposer()
    out_path = str(tmp_path / "clean_test.wav")
    text = '“Landing,” (gear) down!'
    config = SynthesisConfig(engine_name="offline", word_pause_ms=100, audio_format="wav")

    path, dur, words = composer.compose_speech(text, out_path, config)
    assert os.path.exists(path)
    assert words == 3
