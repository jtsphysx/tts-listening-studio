"""Unit tests for 100% Offline SAPI5 TTS Engine.
"""

import os
import pytest
from tts_engine.offline_sapi import OfflineSapiTTS
from tts_engine.base import SynthesisConfig


def test_offline_voices_discovery():
    provider = OfflineSapiTTS()
    voices = provider.get_voices()
    assert len(voices) > 0
    assert any(v.is_offline for v in voices)


def test_offline_synthesis_to_wav(tmp_path):
    provider = OfflineSapiTTS()
    out_wav = str(tmp_path / "offline_test.wav")
    config = SynthesisConfig(engine_name="offline", rate=175)

    res_path = provider.synthesize_to_wav("Runway three five cleared for takeoff.", out_wav, config)
    assert os.path.exists(res_path)
    assert os.path.getsize(res_path) > 1000


def test_offline_empty_text_error(tmp_path):
    provider = OfflineSapiTTS()
    out_wav = str(tmp_path / "empty.wav")
    config = SynthesisConfig(engine_name="offline")

    with pytest.raises(ValueError):
        provider.synthesize_to_wav("   ", out_wav, config)
