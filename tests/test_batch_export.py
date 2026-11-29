"""Unit tests for Batch Processing, Master Audio Generation, and ZIP Bundling.
"""

import os
import json
import zipfile
import pytest
from tts_engine.batch_processor import BatchProcessor
from tts_engine.audio_composer import AudioComposer
from tts_engine.base import SynthesisConfig


def test_batch_processing_and_zip(tmp_path):
    out_dir = str(tmp_path / "batch_out")
    texts = [
        "Landing gear down and locked.",
        "Cleared to land runway three five."
    ]

    composer = AudioComposer()
    processor = BatchProcessor(composer=composer)
    config = SynthesisConfig(engine_name="offline", word_pause_ms=0, audio_format="mp3")

    result = processor.process_texts(
        texts=texts,
        output_dir=out_dir,
        config=config,
        inter_item_pause_ms=500,
        create_master=True,
        create_zip=True,
        verify_with_whisper=False
    )

    assert result.total_items == 2
    assert len(result.items) == 2
    assert result.master_audio_path is not None
    assert os.path.exists(result.master_audio_path)
    assert result.zip_archive_path is not None
    assert os.path.exists(result.zip_archive_path)

    # Verify ZIP contents
    with zipfile.ZipFile(result.zip_archive_path, "r") as zf:
        namelist = zf.namelist()
        assert any(n.endswith(".mp3") for n in namelist)
        assert "final_set_master.mp3" in namelist
        assert "manifest.json" in namelist

    # Verify manifest.json
    with open(result.manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
        assert manifest["total_items"] == 2
        assert len(manifest["items"]) == 2
