"""Offline Local TTS Provider using pyttsx3 and SAPI5.
Runs 100% locally on user machine without internet or API keys.
"""

import os
import sys
import logging
from typing import List, Optional
try:
    import pyttsx3
except ImportError:
    pyttsx3 = None
from tts_engine.base import BaseTTSProvider, TTSVoice, SynthesisConfig

logger = logging.getLogger(__name__)


class OfflineSapiTTS(BaseTTSProvider):
    """Local offline TTS backend utilizing Windows SAPI5 / pyttsx3."""

    def __init__(self):
        self._cached_voices: Optional[List[TTSVoice]] = None

    @classmethod
    def is_available(cls) -> bool:
        """Check whether pyttsx3 / local SAPI5 engine is available on this OS."""
        if pyttsx3 is None:
            return False
        if sys.platform != "win32":
            try:
                eng = pyttsx3.init()
                eng.stop()
                return True
            except Exception:
                return False
        return True

    def _create_engine(self):
        if pyttsx3 is None:
            raise RuntimeError("pyttsx3 is not installed in this environment. Please use Neural Edge TTS.")
        try:
            return pyttsx3.init()
        except Exception as e:
            logger.error(f"Failed to initialize pyttsx3 engine: {e}")
            raise RuntimeError(f"Could not initialize local offline TTS engine: {e}")

    def get_voices(self) -> List[TTSVoice]:
        """Discover locally installed voices."""
        if self._cached_voices is not None:
            return self._cached_voices

        voices: List[TTSVoice] = []
        try:
            engine = self._create_engine()
            raw_voices = engine.getProperty('voices') or []
            for v in raw_voices:
                lang = "en-US"
                if hasattr(v, 'languages') and v.languages:
                    lang = v.languages[0] if isinstance(v.languages, list) else str(v.languages)
                elif "turkish" in v.name.lower() or "tr" in v.id.lower():
                    lang = "tr-TR"

                gender = "female" if "zira" in v.name.lower() or "eva" in v.name.lower() else "male"
                voices.append(TTSVoice(
                    id=v.id,
                    name=v.name,
                    language=lang,
                    gender=gender,
                    is_offline=True,
                    description=f"Local Offline Voice: {v.name}"
                ))
            try:
                engine.stop()
            except Exception:
                pass
        except Exception as e:
            logger.warning(f"Voice discovery failed, providing default fallback: {e}")
            voices.append(TTSVoice(
                id="default",
                name="System Default Offline Voice",
                language="en-US",
                gender="neutral",
                is_offline=True
            ))

        self._cached_voices = voices
        return voices

    def synthesize_to_wav(self, text: str, output_wav_path: str, config: SynthesisConfig) -> str:
        """Synthesize text to WAV file on disk."""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Input text cannot be empty.")

        os.makedirs(os.path.dirname(os.path.abspath(output_wav_path)), exist_ok=True)

        engine = self._create_engine()
        try:
            # Set speech rate
            if config.rate:
                engine.setProperty('rate', int(config.rate))

            # Set volume (0.0 to 1.0)
            if config.volume is not None:
                engine.setProperty('volume', float(max(0.0, min(1.0, config.volume))))

            # Select voice if specified
            if config.voice:
                for v in self.get_voices():
                    if config.voice == v.id or config.voice.lower() in v.name.lower():
                        engine.setProperty('voice', v.id)
                        break

            # Save to temporary or destination WAV
            engine.save_to_file(clean_text, output_wav_path)
            engine.runAndWait()

            if not os.path.exists(output_wav_path) or os.path.getsize(output_wav_path) == 0:
                raise RuntimeError(f"Synthesizer failed to write WAV file to {output_wav_path}")

            return output_wav_path
        finally:
            try:
                engine.stop()
            except Exception:
                pass
