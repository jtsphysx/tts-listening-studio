"""Base definitions and abstract contracts for Local & Colab TTS Engine.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class TTSVoice:
    id: str
    name: str
    language: str
    gender: str = "neutral"
    is_offline: bool = True
    description: str = ""


@dataclass
class SynthesisConfig:
    engine_name: str = "offline"  # "offline" (pyttsx3/SAPI5) or "edge" (neural)
    voice: Optional[str] = None
    rate: int = 175  # words per minute or edge rate percentage
    rate_percentage: Optional[str] = None  # explicit edge rate offset e.g. "-5%", "+10%"
    volume: float = 1.0  # 0.0 to 1.0
    pitch: str = "+0Hz"
    word_pause_ms: int = 0  # pause inserted between words in milliseconds (0 = natural)
    sentence_pause_ms: int = 500  # pause inserted between sentences / punctuation
    clause_pause_ms: int = 250  # pause inserted for commas / semicolons
    audio_format: str = "mp3"  # "mp3" or "wav"
    mp3_bitrate: str = "192k"


@dataclass
class BatchItemResult:
    index: int
    text: str
    audio_filename: str
    audio_path: str
    duration_ms: int
    word_count: int
    transcription: Optional[str] = None
    wer_score: Optional[float] = None
    verified: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BatchResult:
    total_items: int
    total_duration_ms: int
    items: List[BatchItemResult]
    master_audio_path: Optional[str] = None
    zip_archive_path: Optional[str] = None
    manifest_path: Optional[str] = None


class BaseTTSProvider(ABC):
    """Abstract class for TTS backends (offline SAPI5 and neural edge-tts)."""

    @abstractmethod
    def get_voices(self) -> List[TTSVoice]:
        """Return list of supported voices."""
        pass

    @abstractmethod
    def synthesize_to_wav(self, text: str, output_wav_path: str, config: SynthesisConfig) -> str:
        """Synthesize text to raw WAV file."""
        pass
