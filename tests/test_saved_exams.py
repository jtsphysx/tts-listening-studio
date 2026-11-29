"""Unit and Integration tests for Saved Exams Manager and REST Endpoints.
"""

import os
import json
import shutil
import tempfile
import threading
import urllib.request
from http.server import HTTPServer
from pathlib import Path
import pytest

from tts_engine.saved_exams import SavedExamManager
from web_server import TTSStudioRequestHandler, saved_manager


class TestSavedExamManager:
    """Tests for filesystem persistence, mirroring, indexing, and deletion."""

    def test_save_exam_without_audio(self, tmp_path):
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        sample_data = {
            "title": "Ingilizce Listening Deneme 1",
            "filename": "deneme1.docx",
            "raw_text": "21- First question text.\n22- Second question text.",
            "ssml": "<speak><s>Test SSML</s></speak>",
            "engine": "edge",
            "voices": {"voice1": "en-US-GuyNeural", "voice2": "en-US-JennyNeural"},
            "rate": "0.75",
            "questions": [
                {"index": 21, "clean_text": "First question text.", "filename": "q21_first_question.mp3"},
                {"index": 22, "clean_text": "Second question text.", "filename": "q22_second_question.mp3"}
            ]
        }

        saved = mgr.save_exam(sample_data)
        exam_id = saved["id"]
        assert exam_id.startswith("exam_")
        assert saved["title"] == "Ingilizce Listening Deneme 1"
        assert saved["question_count"] == 2
        assert saved["has_audio"] is False

        # Verify disk files in primary
        save_folder = primary / "saved" / exam_id
        assert save_folder.exists()
        assert (save_folder / "manifest.json").exists()
        assert (save_folder / "exam.ssml").exists()
        assert (save_folder / "exam_text.txt").exists()

        # Verify mirrored in mirror_dir
        mirror_folder = mirror / "saved" / exam_id
        assert mirror_folder.exists()
        assert (mirror_folder / "manifest.json").exists()

        # Verify list_exams returns it
        exams = mgr.list_exams()
        assert len(exams) == 1
        assert exams[0]["id"] == exam_id

    def test_save_draft_ignores_existing_audio_in_source_dir(self, tmp_path):
        """Verify that when saving a draft (has_audio=False), existing audio in source_audio_dir is NOT copied."""
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        source_dir = tmp_path / "previous_synthesis"
        source_dir.mkdir(parents=True, exist_ok=True)

        # Stale audio left from an older exam
        (source_dir / "listening_exam_master.mp3").write_bytes(b"STALE_MASTER")
        (source_dir / "q01_old.mp3").write_bytes(b"OLD_Q")

        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)
        draft_data = {
            "title": "Taslak Sınav",
            "raw_text": "Draft questions...",
            "ssml": "<speak>Draft</speak>",
            "has_audio": False,
            "copy_from_current": False
        }

        saved = mgr.save_exam(draft_data, source_audio_dir=str(source_dir))
        assert saved["has_audio"] is False
        assert saved["master_url"] is None
        assert saved["zip_url"] is None

        # Verify no audio files in save folder
        save_folder = primary / "saved" / saved["id"]
        assert not (save_folder / "listening_exam_master.mp3").exists()
        assert not (save_folder / "q01_old.mp3").exists()

    def test_update_existing_exam_preserves_audio(self, tmp_path):
        """Verify updating an existing saved exam in-place retains its audio."""
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        source_dir = tmp_path / "source_audio"
        source_dir.mkdir(parents=True, exist_ok=True)
        (source_dir / "listening_exam_master.mp3").write_bytes(b"EXAM_AUDIO")

        # 1. Save initial exam with audio
        initial = mgr.save_exam({
            "title": "Orijinal Sınav",
            "has_audio": True,
            "copy_from_current": True
        }, source_audio_dir=str(source_dir))
        exam_id = initial["id"]
        assert initial["has_audio"] is True

        # 2. Update exam text/title without re-synthesizing (copy_from_current=False)
        updated = mgr.save_exam({
            "id": exam_id,
            "title": "Orijinal Sınav (Düzeltildi)",
            "ssml": "<speak>Updated SSML</speak>",
            "has_audio": True,
            "copy_from_current": False
        })

        assert updated["id"] == exam_id
        assert updated["title"] == "Orijinal Sınav (Düzeltildi)"
        assert updated["has_audio"] is True
        assert (primary / "saved" / exam_id / "listening_exam_master.mp3").read_bytes() == b"EXAM_AUDIO"

    def test_save_copy_from_source_exam_id(self, tmp_path):
        """Verify saving a new copy with source_exam_id copies the audio from the original."""
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        source_dir = tmp_path / "source_audio"
        source_dir.mkdir(parents=True, exist_ok=True)
        (source_dir / "listening_exam_master.mp3").write_bytes(b"ORIG_AUDIO")

        # Original
        orig = mgr.save_exam({"title": "Orig", "has_audio": True, "copy_from_current": True}, source_audio_dir=str(source_dir))
        orig_id = orig["id"]

        # Copy into new exam
        copy_exam = mgr.save_exam({
            "title": "Copy of Orig",
            "source_exam_id": orig_id,
            "has_audio": True,
            "copy_from_current": False
        })

        assert copy_exam["id"] != orig_id
        assert copy_exam["has_audio"] is True
        assert (primary / "saved" / copy_exam["id"] / "listening_exam_master.mp3").read_bytes() == b"ORIG_AUDIO"

    def test_sync_bidirectional(self, tmp_path):
        """Verify bidirectional sync restores missing folders between primary and mirror."""
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        # Save exam
        saved = mgr.save_exam({"title": "Sync Test", "ssml": "<speak>Sync</speak>"})
        exam_id = saved["id"]

        # Simulate primary folder being deleted (e.g. fresh environment or rebuild)
        shutil.rmtree(str(primary / "saved" / exam_id))
        (primary / "saved_exams.json").unlink()

        # Listing exams should sync from mirror back into primary
        exams = mgr.list_exams()
        assert len(exams) == 1
        assert exams[0]["id"] == exam_id
        assert (primary / "saved" / exam_id / "manifest.json").exists()

    def test_save_exam_with_audio_copy(self, tmp_path):
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        source_dir = tmp_path / "current_synthesis"
        source_dir.mkdir(parents=True, exist_ok=True)

        # Create dummy audio files in source_dir
        (source_dir / "listening_exam_master.mp3").write_bytes(b"MASTER_AUDIO_BYTES")
        (source_dir / "listening_exam_audio.zip").write_bytes(b"ZIP_ARCHIVE_BYTES")
        (source_dir / "q01_directions.mp3").write_bytes(b"Q1_AUDIO")
        (source_dir / "q02_question.mp3").write_bytes(b"Q2_AUDIO")

        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)
        sample_data = {
            "title": "Tam Sesli Sınav",
            "raw_text": "Directions... Q1...",
            "ssml": "<speak>Exam</speak>",
            "has_audio": True,
            "total_duration_ms": 45000,
            "questions": [
                {"index": 1, "filename": "q01_directions.mp3", "text": "Directions"},
                {"index": 2, "filename": "q02_question.mp3", "text": "Question 1"}
            ]
        }

        saved = mgr.save_exam(sample_data, source_audio_dir=str(source_dir))
        exam_id = saved["id"]
        assert saved["has_audio"] is True
        assert saved["master_url"] == f"/output/emretts/saved/{exam_id}/listening_exam_master.mp3"
        assert saved["zip_url"] == f"/output/emretts/saved/{exam_id}/listening_exam_audio.zip"

        # Check files copied to primary
        save_folder = primary / "saved" / exam_id
        assert (save_folder / "listening_exam_master.mp3").read_bytes() == b"MASTER_AUDIO_BYTES"
        assert (save_folder / "listening_exam_audio.zip").read_bytes() == b"ZIP_ARCHIVE_BYTES"
        assert (save_folder / "q01_directions.mp3").read_bytes() == b"Q1_AUDIO"
        assert (save_folder / "q02_question.mp3").read_bytes() == b"Q2_AUDIO"

        # Check mirror has them too
        mirror_folder = mirror / "saved" / exam_id
        assert (mirror_folder / "listening_exam_master.mp3").read_bytes() == b"MASTER_AUDIO_BYTES"

    def test_get_and_delete_exam(self, tmp_path):
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        saved = mgr.save_exam({"title": "Silinecek Sınav", "ssml": "<speak>Test</speak>"})
        exam_id = saved["id"]

        # Get exam
        retrieved = mgr.get_exam(exam_id)
        assert retrieved is not None
        assert retrieved["title"] == "Silinecek Sınav"

        # Delete exam
        deleted = mgr.delete_exam(exam_id)
        assert deleted is True

        # Verify folder and index updated
        assert not (primary / "saved" / exam_id).exists()
        assert not (mirror / "saved" / exam_id).exists()
        assert len(mgr.list_exams()) == 0
        assert mgr.get_exam(exam_id) is None

    def test_rebuild_index_from_fs(self, tmp_path):
        primary = tmp_path / "primary"
        mirror = tmp_path / "mirror"
        mgr = SavedExamManager(primary_dir=primary, mirror_dir=mirror)

        saved = mgr.save_exam({"title": "Index Test Sınavı", "ssml": "<speak>Hi</speak>"})
        exam_id = saved["id"]

        # Remove the index file to simulate loss
        index_file = primary / "saved_exams.json"
        if index_file.exists():
            index_file.unlink()

        # Re-list should rebuild index from filesystem
        exams = mgr.list_exams()
        assert len(exams) == 1
        assert exams[0]["id"] == exam_id


@pytest.fixture(scope="module")
def web_server_instance():
    server = HTTPServer(("127.0.0.1", 0), TTSStudioRequestHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


class TestSavedExamsApi:
    """REST API endpoint tests for /api/saved_exams."""

    def test_api_saved_exams_crud_workflow(self, web_server_instance):
        base_url = web_server_instance

        # 1. POST: Save an exam
        save_payload = json.dumps({
            "title": "API Test Sınavı 2026",
            "filename": "api_test.docx",
            "raw_text": "21- Hello world.",
            "ssml": "<speak>21- Hello world.</speak>",
            "engine": "edge",
            "voices": {"voice1": "en-US-GuyNeural"},
            "rate": "0.75",
            "questions": [{"index": 21, "text": "Hello world."}],
            "has_audio": False
        }).encode("utf-8")

        req = urllib.request.Request(
            f"{base_url}/api/saved_exams",
            data=save_payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["success"] is True
            exam = data["exam"]
            created_id = exam["id"]
            assert exam["title"] == "API Test Sınavı 2026"
            assert exam["has_audio"] is False

        # 1b. POST: Update the exam
        update_payload = json.dumps({
            "id": created_id,
            "title": "API Test Sınavı 2026 (Güncellendi)",
            "ssml": "<speak>Updated SSML</speak>",
            "has_audio": False
        }).encode("utf-8")
        req_update = urllib.request.Request(
            f"{base_url}/api/saved_exams",
            data=update_payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req_update) as resp:
            assert resp.status == 200
            up_data = json.loads(resp.read().decode("utf-8"))
            assert up_data["exam"]["id"] == created_id
            assert up_data["exam"]["title"] == "API Test Sınavı 2026 (Güncellendi)"

        # 2. GET: List all exams
        req_list = urllib.request.Request(f"{base_url}/api/saved_exams")
        with urllib.request.urlopen(req_list) as resp:
            assert resp.status == 200
            list_data = json.loads(resp.read().decode("utf-8"))
            assert list_data["success"] is True
            ids = [x["id"] for x in list_data["exams"]]
            assert created_id in ids

        # 3. GET: Get single exam by id
        req_single = urllib.request.Request(f"{base_url}/api/saved_exams?id={created_id}")
        with urllib.request.urlopen(req_single) as resp:
            assert resp.status == 200
            single_data = json.loads(resp.read().decode("utf-8"))
            assert single_data["success"] is True
            assert single_data["exam"]["id"] == created_id

        # 4. DELETE: Delete the exam
        req_del = urllib.request.Request(f"{base_url}/api/saved_exams?id={created_id}", method="DELETE")
        with urllib.request.urlopen(req_del) as resp:
            assert resp.status == 200
            del_data = json.loads(resp.read().decode("utf-8"))
            assert del_data["success"] is True
            assert del_data["deleted_id"] == created_id

        # 5. GET single should now be 404
        req_after_del = urllib.request.Request(f"{base_url}/api/saved_exams?id={created_id}")
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_after_del)
        assert exc_info.value.code == 404
