"""Audio Composer with Word-Level and Sentence-Level Pause Insertion.
Controls gaps between words, clauses, and sentences, and encodes to MP3/WAV.
"""

import os
import re
import tempfile
import logging
from typing import List, Tuple, Union
from pydub import AudioSegment
from pydub.silence import detect_leading_silence
from tts_engine.base import BaseTTSProvider, SynthesisConfig
from tts_engine.offline_sapi import OfflineSapiTTS
from tts_engine.neural_edge import NeuralEdgeTTS
from tts_engine.piper_tts import PiperTTS

logger = logging.getLogger(__name__)


def parse_pause_tag(tag_str: str) -> int:
    """Parse pause tag like [pause:500ms] or [silence:1.5s] into milliseconds."""
    m = re.search(r'(?:pause|silence|gap):(\d+(?:\.\d+)?)(ms|s)?', tag_str, re.IGNORECASE)
    if not m:
        return 500
    val = float(m.group(1))
    unit = (m.group(2) or 'ms').lower()
    if unit == 's':
        return int(val * 1000)
    return int(val)


def trim_edge_silence(sound: AudioSegment, silence_threshold=-42.0, chunk_size=10) -> AudioSegment:
    """Trim leading and trailing silence from synthesized word chunks."""
    start_trim = detect_leading_silence(sound, silence_threshold=silence_threshold, chunk_size=chunk_size)
    end_trim = detect_leading_silence(sound.reverse(), silence_threshold=silence_threshold, chunk_size=chunk_size)
    duration = len(sound)
    if start_trim + end_trim >= duration:
        return sound
    # Keep small 10ms padding for smooth attack/decay
    pad = 10
    start = max(0, start_trim - pad)
    end = min(duration, duration - end_trim + pad)
    return sound[start:end]


class AudioComposer:
    """Handles text parsing, pause insertion, and audio concatenation."""

    def __init__(
        self,
        offline_provider: BaseTTSProvider = None,
        edge_provider: BaseTTSProvider = None,
        piper_provider: BaseTTSProvider = None
    ):
        self.offline_provider = offline_provider or OfflineSapiTTS()
        self.edge_provider = edge_provider or NeuralEdgeTTS()
        self.piper_provider = piper_provider or PiperTTS()

    def get_provider(self, config: SynthesisConfig) -> BaseTTSProvider:
        if config.engine_name == "edge":
            return self.edge_provider
        elif config.engine_name == "piper":
            return self.piper_provider
        return self.offline_provider

    def compose_speech(self, text: str, output_path: str, config: SynthesisConfig) -> Tuple[str, int, int]:
        """Synthesize text with custom inter-word and inter-sentence pauses.
        
        Returns:
            Tuple of (output_file_path, duration_ms, word_count)
        """
        text = text.strip()
        if not text:
            raise ValueError("Input text cannot be empty.")

        provider = self.get_provider(config)
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        # Count total words in text (ignoring inline pause tags)
        text_no_tags = re.sub(r'\[(pause|silence|gap):[^\]]+\]', '', text, flags=re.IGNORECASE)
        words_only = re.findall(r'\b[\w\'-]+\b', text_no_tags)
        total_words = len(words_only)

        # Mode A: If word_pause_ms > 0, we split word by word and insert exact silence
        if config.word_pause_ms > 0:
            audio = self._compose_word_by_word(text, provider, config)
        else:
            # Mode B: Natural phrasing with sentence/clause pause insertion and tag handling
            audio = self._compose_natural_phrased(text, provider, config)

        # Export to MP3 or WAV
        fmt = config.audio_format.lower()
        if fmt == "mp3":
            audio.export(output_path, format="mp3", bitrate=config.mp3_bitrate)
        else:
            audio.export(output_path, format="wav")

        duration_ms = len(audio)
        return output_path, duration_ms, total_words

    def _compose_word_by_word(
        self, text: str, provider: BaseTTSProvider, config: SynthesisConfig
    ) -> AudioSegment:
        """Synthesizes word-by-word with precise silence inserted between words."""
        # Replace inline tags with token placeholders
        tag_map = {}
        tag_counter = 0

        def replace_tag(m):
            nonlocal tag_counter
            placeholder = f"__TAG_{tag_counter}__"
            tag_map[placeholder] = parse_pause_tag(m.group(0))
            tag_counter += 1
            return f" {placeholder} "

        cleaned = re.sub(r'\[(pause|silence|gap):[^\]]+\]', replace_tag, text, flags=re.IGNORECASE)
        tokens = cleaned.split()

        combined_audio = AudioSegment.empty()
        ref_frame_rate = 22050
        ref_sample_width = 2
        ref_channels = 1

        with tempfile.TemporaryDirectory() as tmp_dir:
            for idx, token in enumerate(tokens):
                # Check if token is a custom pause tag
                if token in tag_map:
                    pause_len = tag_map[token]
                    silence = AudioSegment.silent(duration=pause_len, frame_rate=ref_frame_rate)
                    combined_audio += silence
                    continue

                # Strip leading/trailing quotes, brackets, and symbols
                token_clean = token.strip('"\'“”‘’()[]{}<>«»')
                punct_match = re.search(r'([.,!?;:]+)$', token_clean)
                punct = punct_match.group(1) if punct_match else ""
                clean_word = token_clean[:-len(punct)].strip() if punct else token_clean.strip()

                if not clean_word:
                    # If token was only punctuation (e.g. ellipsis "...")
                    if punct and idx < len(tokens) - 1:
                        gap_ms = config.sentence_pause_ms if any(p in punct for p in ['.', '!', '?']) else config.clause_pause_ms
                        if gap_ms > 0:
                            combined_audio += AudioSegment.silent(duration=gap_ms, frame_rate=ref_frame_rate)
                    continue

                tmp_wav = os.path.join(tmp_dir, f"token_{idx}.wav")
                try:
                    provider.synthesize_to_wav(clean_word, tmp_wav, config)
                    segment = AudioSegment.from_wav(tmp_wav)
                    # Normalize parameters
                    ref_frame_rate = segment.frame_rate
                    ref_sample_width = segment.sample_width
                    ref_channels = segment.channels
                    # Trim edge silence for clean word boundary
                    trimmed = trim_edge_silence(segment)
                    combined_audio += trimmed
                except Exception as e:
                    logger.warning(f"Error synthesizing word '{clean_word}': {e}")
                    continue

                # Determine silence after this word
                if idx < len(tokens) - 1:
                    next_token = tokens[idx + 1]
                    # If the next token is an explicit pause tag, do NOT insert default word silence!
                    if next_token in tag_map:
                        continue

                    if any(p in punct for p in ['.', '!', '?']):
                        gap_ms = config.sentence_pause_ms
                    elif any(p in punct for p in [',', ';', ':']):
                        gap_ms = config.clause_pause_ms
                    else:
                        gap_ms = config.word_pause_ms

                    if gap_ms > 0:
                        silence = AudioSegment.silent(
                            duration=gap_ms,
                            frame_rate=ref_frame_rate
                        )
                        combined_audio += silence

        if len(combined_audio) == 0:
            # Fallback if all tokens failed
            combined_audio = AudioSegment.silent(duration=500, frame_rate=22050)

        return combined_audio

    def _compose_natural_phrased(
        self, text: str, provider: BaseTTSProvider, config: SynthesisConfig
    ) -> AudioSegment:
        """Synthesizes text in natural sentence blocks with sentence-level pauses."""
        # Split by custom pause tags first
        parts = re.split(r'(\[(?:pause|silence|gap):[^\]]+\])', text, flags=re.IGNORECASE)
        combined_audio = AudioSegment.empty()
        ref_frame_rate = 22050

        with tempfile.TemporaryDirectory() as tmp_dir:
            chunk_idx = 0
            for part in parts:
                if not part.strip():
                    continue

                if re.match(r'^\[(?:pause|silence|gap):[^\]]+\]$', part, re.IGNORECASE):
                    pause_ms = parse_pause_tag(part)
                    silence = AudioSegment.silent(duration=pause_ms, frame_rate=ref_frame_rate)
                    combined_audio += silence
                    continue

                # First split lines
                lines = [l.strip() for l in part.splitlines() if l.strip()]
                all_sentences = []
                for line in lines:
                    # Avoid splitting on single digit list prefixes (e.g. "1. ") or common abbreviations
                    line_sentences = [
                        s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9\"\'“]|$)', line)
                        if s.strip()
                    ]
                    all_sentences.extend(line_sentences)

                for s_idx, sentence in enumerate(all_sentences):
                    tmp_wav = os.path.join(tmp_dir, f"sent_{chunk_idx}.wav")
                    chunk_idx += 1
                    try:
                        provider.synthesize_to_wav(sentence, tmp_wav, config)
                        segment = AudioSegment.from_wav(tmp_wav)
                        ref_frame_rate = segment.frame_rate
                        combined_audio += segment
                    except Exception as e:
                        logger.warning(f"Error synthesizing sentence '{sentence[:30]}...': {e}")
                        continue

                    # Insert sentence pause if there is a next sentence
                    if s_idx < len(all_sentences) - 1 and config.sentence_pause_ms > 0:
                        silence = AudioSegment.silent(
                            duration=config.sentence_pause_ms,
                            frame_rate=ref_frame_rate
                        )
                        combined_audio += silence

        if len(combined_audio) == 0:
            combined_audio = AudioSegment.silent(duration=500, frame_rate=22050)

        return combined_audio
