"""Unit tests for Whisper Verification, WER calculation, and Subtitle Generation.
"""

import os
import pytest
from tts_engine.whisper_verifier import compute_wer, WhisperVerifier
from tts_engine.audio_composer import AudioComposer
from tts_engine.base import SynthesisConfig


def test_compute_wer():
    # Exact match
    assert compute_wer("landing gear locked", "landing gear locked") == 0.0
    # Case insensitive
    assert compute_wer("Landing Gear Locked", "landing gear locked") == 0.0
    # Punctuation invariance (periods, commas, hyphens)
    assert compute_wer("Landing checklist completed.", "landing checklist completed") == 0.0
    assert compute_wer("Flaps are used for most landings, because they permit a lower approach speed.",
                       "Flaps are used for most landings because they permit a lower approach speed") == 0.0
    # 1 substitution out of 3 words = 0.333
    wer_sub = compute_wer("landing gear locked", "landing gear down")
    assert 0.3 < wer_sub < 0.35
    # Empty reference vs non-empty
    assert compute_wer("", "word") == 1.0
    # Both empty
    assert compute_wer("", "") == 0.0


def test_whisper_verifier_on_audio(tmp_path):
    # Synthesize small audio file
    composer = AudioComposer()
    audio_path = str(tmp_path / "test_verify.mp3")
    ref_text = "Landing checklist completed."

    config = SynthesisConfig(engine_name="offline", word_pause_ms=0, audio_format="mp3")
    composer.compose_speech(ref_text, audio_path, config)
    assert os.path.exists(audio_path)

    # Run Whisper verification
    verifier = WhisperVerifier(model_name="tiny")
    res = verifier.verify_audio(audio_path, reference_text=ref_text)

    assert "transcription" in res
    assert len(res["transcription"]) > 0
    assert "accuracy_pct" in res
    assert res["accuracy_pct"] >= 50.0  # Should be high accuracy
    assert "srt_path" in res
    assert os.path.exists(res["srt_path"])
