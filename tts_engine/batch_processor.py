"""Batch Processor for Bulk MP3 Synthesis and Zip Bundling.
Processes lists of phrases/paragraphs, generates individual MP3s, creates
a merged master track, and packages a complete final set ZIP archive.
"""

import os
import re
import json
import zipfile
import logging
from typing import List, Dict, Any, Optional
from pydub import AudioSegment
from tts_engine.base import SynthesisConfig, BatchItemResult, BatchResult
from tts_engine.audio_composer import AudioComposer
from tts_engine.whisper_verifier import WhisperVerifier

logger = logging.getLogger(__name__)


def slugify(text: str, max_len: int = 30) -> str:
    """Generate safe filename slug from text."""
    slug = re.sub(r'[^\w\s-]', '', text.lower()).strip()
    slug = re.sub(r'[-\s]+', '_', slug)
    return slug[:max_len] if slug else "item"


class BatchProcessor:
    """Orchestrates bulk speech generation and packaging."""

    def __init__(self, composer: Optional[AudioComposer] = None, verifier: Optional[WhisperVerifier] = None):
        self.composer = composer or AudioComposer()
        self.verifier = verifier

    def process_texts(
        self,
        texts: List[str],
        output_dir: str,
        config: SynthesisConfig,
        inter_item_pause_ms: int = 1500,
        create_master: bool = True,
        create_zip: bool = True,
        verify_with_whisper: bool = False
    ) -> BatchResult:
        """Batch synthesizes a collection of texts into MP3s and creates final set ZIP."""
        clean_texts = [t.strip() for t in texts if t.strip()]
        if not clean_texts:
            raise ValueError("No valid texts provided for batch processing.")

        os.makedirs(output_dir, exist_ok=True)
        items_result: List[BatchItemResult] = []
        master_audio = AudioSegment.empty()
        total_duration_ms = 0

        logger.info(f"Starting batch synthesis for {len(clean_texts)} items in '{output_dir}'")

        for idx, text in enumerate(clean_texts, start=1):
            slug = slugify(text)
            filename = f"{idx:03d}_{slug}.mp3"
            item_path = os.path.join(output_dir, filename)

            try:
                out_path, duration_ms, word_count = self.composer.compose_speech(
                    text, item_path, config
                )
                total_duration_ms += duration_ms

                item_segment = AudioSegment.from_file(out_path)
                if create_master:
                    if len(master_audio) > 0 and inter_item_pause_ms > 0:
                        master_audio += AudioSegment.silent(
                            duration=inter_item_pause_ms,
                            frame_rate=item_segment.frame_rate
                        )
                    master_audio += item_segment

                # Whisper verification if requested
                transcription = None
                wer_score = None
                verified = False
                if verify_with_whisper and self.verifier is not None:
                    try:
                        v_res = self.verifier.verify_audio(out_path, reference_text=text)
                        transcription = v_res.get("transcription")
                        wer_score = v_res.get("wer")
                        verified = True
                    except Exception as ve:
                        logger.warning(f"Whisper verification skipped for item {idx}: {ve}")

                items_result.append(BatchItemResult(
                    index=idx,
                    text=text,
                    audio_filename=filename,
                    audio_path=out_path,
                    duration_ms=duration_ms,
                    word_count=word_count,
                    transcription=transcription,
                    wer_score=wer_score,
                    verified=verified
                ))
            except Exception as e:
                logger.error(f"Failed to synthesize batch item {idx} ('{text[:30]}...'): {e}")

        # Export Master Audio if requested
        master_path = None
        if create_master and len(master_audio) > 0:
            master_path = os.path.join(output_dir, "final_set_master.mp3")
            master_audio.export(master_path, format="mp3", bitrate=config.mp3_bitrate)

        # Write manifest.json
        manifest_path = os.path.join(output_dir, "manifest.json")
        manifest_data = {
            "total_items": len(items_result),
            "total_duration_sec": round(total_duration_ms / 1000.0, 2),
            "engine": config.engine_name,
            "voice": config.voice,
            "word_pause_ms": config.word_pause_ms,
            "sentence_pause_ms": config.sentence_pause_ms,
            "items": [
                {
                    "index": item.index,
                    "text": item.text,
                    "file": item.audio_filename,
                    "duration_ms": item.duration_ms,
                    "words": item.word_count,
                    "transcription": item.transcription,
                    "wer": item.wer_score
                }
                for item in items_result
            ]
        }
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2, ensure_ascii=False)

        # Create final ZIP bundle
        zip_path = None
        if create_zip:
            zip_path = os.path.join(output_dir, "final_set_audio.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for item in items_result:
                    if os.path.exists(item.audio_path):
                        zf.write(item.audio_path, arcname=item.audio_filename)
                    # Check for SRT if created
                    srt_file = os.path.splitext(item.audio_path)[0] + ".srt"
                    if os.path.exists(srt_file):
                        zf.write(srt_file, arcname=os.path.basename(srt_file))
                if master_path and os.path.exists(master_path):
                    zf.write(master_path, arcname="final_set_master.mp3")
                if os.path.exists(manifest_path):
                    zf.write(manifest_path, arcname="manifest.json")

        return BatchResult(
            total_items=len(items_result),
            total_duration_ms=total_duration_ms,
            items=items_result,
            master_audio_path=master_path,
            zip_archive_path=zip_path,
            manifest_path=manifest_path
        )
