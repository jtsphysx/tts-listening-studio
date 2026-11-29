"""Neural Edge TTS Provider.
Free neural speech synthesis alternative when internet is available.
"""

import os
import sys
import asyncio
import subprocess
import logging
from typing import List
from tts_engine.base import BaseTTSProvider, TTSVoice, SynthesisConfig

logger = logging.getLogger(__name__)


POPULAR_NEURAL_VOICES = [
    TTSVoice("en-US-JennyNeural", "Jenny (US Neural)", "en-US", "female", False, "Clear standard American English"),
    TTSVoice("en-US-GuyNeural", "Guy (US Neural)", "en-US", "male", False, "Professional American English"),
    TTSVoice("en-US-AriaNeural", "Aria (US Neural)", "en-US", "female", False, "Expressive American English"),
    TTSVoice("en-GB-SoniaNeural", "Sonia (UK Neural)", "en-GB", "female", False, "British English standard"),
    TTSVoice("en-GB-RyanNeural", "Ryan (UK Neural)", "en-GB", "male", False, "British English pilot voice"),
    TTSVoice("tr-TR-AhmetNeural", "Ahmet (Turkish Neural)", "tr-TR", "male", False, "Doğal Türkçe Erkek Sesi"),
    TTSVoice("tr-TR-EmelNeural", "Emel (Turkish Neural)", "tr-TR", "female", False, "Doğal Türkçe Kadın Sesi"),
]


class NeuralEdgeTTS(BaseTTSProvider):
    """Neural TTS backend using edge-tts."""

    def get_voices(self) -> List[TTSVoice]:
        return POPULAR_NEURAL_VOICES

    def _convert_mp3_to_wav(self, mp3_path: str, wav_path: str):
        cmd = [
            "ffmpeg", "-y", "-i", mp3_path,
            "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1",
            wav_path
        ]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg conversion from MP3 to WAV failed: {result.stderr.decode('utf-8', errors='ignore')}")

    async def _synthesize_async(self, text: str, temp_mp3: str, voice: str, rate_str: str, pitch_str: str):
        import edge_tts
        communicate = edge_tts.Communicate(text, voice=voice, rate=rate_str, pitch=pitch_str)
        await communicate.save(temp_mp3)

    def synthesize_to_wav(self, text: str, output_wav_path: str, config: SynthesisConfig) -> str:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Input text cannot be empty.")

        os.makedirs(os.path.dirname(os.path.abspath(output_wav_path)), exist_ok=True)
        temp_mp3 = output_wav_path + ".temp.mp3"

        voice = config.voice or "en-US-JennyNeural"
        # Determine rate offset
        rate_offset = "+0%"
        if config.rate_percentage:
            rate_offset = config.rate_percentage
        elif config.rate and config.rate != 175:
            # Map 100-250 wpm to percentage offset (-30% to +30%)
            diff_pct = int(((config.rate - 175) / 175) * 50)
            sign = "+" if diff_pct >= 0 else ""
            rate_offset = f"{sign}{diff_pct}%"

        pitch = config.pitch or "+0Hz"

        try:
            # Run async synthesis in synchronous loop
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # If called from an active event loop
                    import nest_asyncio
                    nest_asyncio.apply()
                    loop.run_until_complete(self._synthesize_async(clean_text, temp_mp3, voice, rate_offset, pitch))
                else:
                    loop.run_until_complete(self._synthesize_async(clean_text, temp_mp3, voice, rate_offset, pitch))
            except RuntimeError:
                asyncio.run(self._synthesize_async(clean_text, temp_mp3, voice, rate_offset, pitch))

            # Convert temp mp3 to standard PCM WAV for audio composer
            self._convert_mp3_to_wav(temp_mp3, output_wav_path)
            return output_wav_path
        finally:
            if os.path.exists(temp_mp3):
                try:
                    os.remove(temp_mp3)
                except OSError:
                    pass
