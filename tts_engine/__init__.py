"""Local & Colab Offline TTS Studio with Whisper Verification.
"""

from tts_engine.base import (
    BaseTTSProvider,
    TTSVoice,
    SynthesisConfig,
    BatchItemResult,
    BatchResult
)
from tts_engine.offline_sapi import OfflineSapiTTS
from tts_engine.neural_edge import NeuralEdgeTTS
from tts_engine.piper_tts import PiperTTS
from tts_engine.audio_composer import AudioComposer, parse_pause_tag
from tts_engine.batch_processor import BatchProcessor
from tts_engine.whisper_verifier import WhisperVerifier, compute_wer
from tts_engine.ssml_processor import (
    SSMLProcessor,
    raw_questions_to_ssml,
    parse_ssml_for_synthesis,
    parse_multivoice_markup,
    format_break_tags,
    parse_time_to_ms,
    parse_prosody_rate
)
from tts_engine.emre_agent import EmreTTSAgent, normalize_exam_text
from tts_engine.saved_exams import SavedExamManager

__all__ = [
    "BaseTTSProvider",
    "TTSVoice",
    "SynthesisConfig",
    "BatchItemResult",
    "BatchResult",
    "OfflineSapiTTS",
    "NeuralEdgeTTS",
    "PiperTTS",
    "AudioComposer",
    "BatchProcessor",
    "WhisperVerifier",
    "parse_pause_tag",
    "compute_wer",
    "SSMLProcessor",
    "raw_questions_to_ssml",
    "parse_ssml_for_synthesis",
    "parse_multivoice_markup",
    "format_break_tags",
    "parse_time_to_ms",
    "parse_prosody_rate",
    "EmreTTSAgent",
    "normalize_exam_text",
    "SavedExamManager",
]
