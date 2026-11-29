"""OpenAI Whisper Verification Engine.
Validates synthesized audio, measures word pauses, calculates WER/accuracy,
and generates SRT/VTT subtitles.
"""

import os
import sys
import re
import json
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path

logger = logging.getLogger(__name__)


def normalize_text(text: str) -> str:
    """Normalize text for speech recognition WER computation.
    Strips pause tags, lowercases, removes punctuation, handles contractions, and collapses whitespace.
    """
    if not text:
        return ""
    # Strip inline pause/silence tags e.g. [pause:500ms], [silence:1.5s]
    text = re.sub(r'\[(?:pause|silence|gap):[^\]]+\]', ' ', text, flags=re.IGNORECASE)
    text = text.lower()
    # Replace hyphens, underscores, slashes with spaces
    text = re.sub(r'[-_/\\]', ' ', text)
    # Remove all punctuation and symbols
    text = re.sub(r'[^\w\s]', '', text)
    # Collapse multiple whitespaces
    return re.sub(r'\s+', ' ', text).strip()


def compute_wer(reference: str, hypothesis: str) -> float:
    """Compute Word Error Rate (WER) between reference and transcribed text.
    Standardized with punctuation and whitespace normalization.
    """
    ref_norm = normalize_text(reference)
    hyp_norm = normalize_text(hypothesis)

    ref_words = ref_norm.split()
    hyp_words = hyp_norm.split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0

    # Levenshtein distance on words
    d = [[0] * (len(hyp_words) + 1) for _ in range(len(ref_words) + 1)]
    for i in range(len(ref_words) + 1):
        d[i][0] = i
    for j in range(len(hyp_words) + 1):
        d[0][j] = j

    for i in range(1, len(ref_words) + 1):
        for j in range(1, len(hyp_words) + 1):
            if ref_words[i - 1] == hyp_words[j - 1]:
                d[i][j] = d[i - 1][j - 1]
            else:
                d[i][j] = min(
                    d[i - 1][j] + 1,      # deletion
                    d[i][j - 1] + 1,      # insertion
                    d[i - 1][j - 1] + 1   # substitution
                )
    return d[len(ref_words)][len(hyp_words)] / len(ref_words)


class WhisperVerifier:
    """Uses Whisper to verify audio quality and timing."""

    def __init__(self, model_name: str = "tiny"):
        self.model_name = model_name
        self._model = None
        self._backend = None  # "faster_whisper" or "openai_whisper"

    def _get_model(self):
        if self._model is not None:
            return self._model

        # Prefer openai-whisper or faster-whisper based on availability
        try:
            import whisper
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self._model = whisper.load_model(self.model_name, device=device)
            self._backend = "openai_whisper"
            logger.info(f"Loaded openai-whisper model '{self.model_name}' on device '{device}'")
            return self._model
        except Exception as e_openai:
            logger.warning(f"Could not load openai-whisper: {e_openai}. Attempting faster-whisper...")
            try:
                from faster_whisper import WhisperModel
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"
                comp_type = "float16" if device == "cuda" else "int8"
                self._model = WhisperModel(self.model_name, device=device, compute_type=comp_type)
                self._backend = "faster_whisper"
                logger.info(f"Loaded faster-whisper model '{self.model_name}' on device '{device}' ({comp_type})")
                return self._model
            except Exception as e_faster:
                logger.error(f"Failed to load any Whisper backend: {e_openai} | {e_faster}")
                raise RuntimeError(f"Failed to initialize Whisper model '{self.model_name}': {e_openai} | {e_faster}")

    def verify_audio(
        self,
        audio_path: str,
        reference_text: str = "",
        language: Optional[str] = None
    ) -> Dict[str, Any]:
        """Transcribe audio and compare with reference text."""
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        model = self._get_model()
        segments_data = []

        if self._backend == "faster_whisper":
            kwargs = {}
            if language:
                kwargs["language"] = language
            segments, info = model.transcribe(audio_path, beam_size=5, **kwargs)
            transcription_parts = []
            for i, s in enumerate(segments, start=1):
                s_text = s.text.strip()
                transcription_parts.append(s_text)
                segments_data.append({
                    "id": i,
                    "start": round(s.start, 3),
                    "end": round(s.end, 3),
                    "duration": round(s.end - s.start, 3),
                    "text": s_text
                })
            transcribed_text = " ".join(transcription_parts).strip()
            detected_language = getattr(info, "language", "")
        else:
            options = {"fp16": False, "verbose": False}
            if language:
                options["language"] = language

            result = model.transcribe(audio_path, **options)
            transcribed_text = result.get("text", "").strip()
            detected_language = result.get("language", "")
            for s in result.get("segments", []):
                segments_data.append({
                    "id": s.get("id"),
                    "start": round(s.get("start", 0), 3),
                    "end": round(s.get("end", 0), 3),
                    "duration": round(s.get("end", 0) - s.get("start", 0), 3),
                    "text": s.get("text", "").strip()
                })

        # Compute WER and Accuracy with punctuation normalization
        wer = compute_wer(reference_text, transcribed_text) if reference_text else 0.0
        accuracy_pct = max(0.0, min(100.0, round((1.0 - wer) * 100, 1)))

        # Generate SRT
        base_no_ext = os.path.splitext(audio_path)[0]
        srt_path = base_no_ext + ".srt"
        self._write_srt(segments_data, srt_path)

        return {
            "audio_file": os.path.basename(audio_path),
            "reference_text": reference_text,
            "transcription": transcribed_text,
            "wer": round(wer, 4),
            "accuracy_pct": accuracy_pct,
            "detected_language": detected_language,
            "segments": segments_data,
            "srt_path": srt_path
        }

    def _write_srt(self, segments: List[Dict[str, Any]], srt_path: str):
        def fmt_time(sec: float) -> str:
            h = int(sec // 3600)
            m = int((sec % 3600) // 60)
            s = int(sec % 60)
            ms = int(round((sec - int(sec)) * 1000))
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

        with open(srt_path, "w", encoding="utf-8") as f:
            for i, seg in enumerate(segments, start=1):
                f.write(f"{i}\n")
                f.write(f"{fmt_time(seg['start'])} --> {fmt_time(seg['end'])}\n")
                f.write(f"{seg['text']}\n\n")

