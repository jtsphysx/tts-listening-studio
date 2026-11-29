#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Saved Exam Manager for Emre-TTS Listening Exams.
Provides persistent storage, retrieval, duplication, and management of
listening exam texts, SSML markup, and synthesized audio assets.
"""

import os
import sys
import json
import shutil
import uuid
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

logger = logging.getLogger("tts_saved_exams")

DEFAULT_DIST_DIR = Path(r"C:\Users\ASUS\colab\dist\TTS_Studio\_internal\output\emretts") if sys.platform == "win32" else None
DEFAULT_DEV_DIR = Path(__file__).resolve().parent.parent / "output" / "emretts"


class SavedExamManager:
    """Manages persistent storage and retrieval of saved listening exams."""

    def __init__(self, primary_dir: Optional[Path] = None, mirror_dir: Optional[Path] = None):
        if primary_dir is not None:
            self.primary_dir = Path(primary_dir).resolve()
        else:
            env_data = os.environ.get("DATA_DIR")
            if env_data:
                self.primary_dir = (Path(env_data) / "emretts").resolve()
            elif getattr(sys, 'frozen', False):
                base = Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
                self.primary_dir = (base / "output" / "emretts").resolve()
            else:
                self.primary_dir = DEFAULT_DEV_DIR.resolve()

        if mirror_dir is not None:
            self.mirror_dir = Path(mirror_dir).resolve()
        elif sys.platform == "win32" and DEFAULT_DIST_DIR is not None and DEFAULT_DIST_DIR.parent.parent.exists():
            if getattr(sys, 'frozen', False):
                self.mirror_dir = DEFAULT_DEV_DIR.resolve()
            else:
                self.mirror_dir = DEFAULT_DIST_DIR.resolve()
        else:
            # On Linux / cloud / other machines, no hardcoded Windows mirror directory
            self.mirror_dir = self.primary_dir

        self._ensure_dirs()

    def _ensure_dirs(self):
        """Ensure storage and saved directories exist."""
        try:
            (self.primary_dir / "saved").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.warning(f"Could not create primary saved dir: {e}")

        try:
            (self.mirror_dir / "saved").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.debug(f"Could not create mirror saved dir: {e}")

    def _get_target_dirs(self) -> List[Path]:
        """Return list of distinct accessible storage directories."""
        dirs = [self.primary_dir]
        if self.mirror_dir != self.primary_dir:
            try:
                (self.mirror_dir / "saved").mkdir(parents=True, exist_ok=True)
                if (self.mirror_dir / "saved").exists():
                    dirs.append(self.mirror_dir)
            except Exception:
                pass
        return dirs

    def _get_index_path(self, base_dir: Path) -> Path:
        return base_dir / "saved_exams.json"

    def _sync_folders_and_indices(self):
        """Synchronize saved exam directories and assets bidirectionally."""
        if self.primary_dir == self.mirror_dir:
            return

        target_dirs = self._get_target_dirs()
        if len(target_dirs) < 2:
            return

        p_saved = self.primary_dir / "saved"
        m_saved = self.mirror_dir / "saved"

        try:
            if m_saved.exists() and p_saved.exists():
                for m_item in m_saved.iterdir():
                    if m_item.is_dir():
                        p_item = p_saved / m_item.name
                        if not p_item.exists():
                            try:
                                shutil.copytree(str(m_item), str(p_item))
                            except Exception:
                                pass
                for p_item in p_saved.iterdir():
                    if p_item.is_dir():
                        m_item = m_saved / p_item.name
                        if not m_item.exists():
                            try:
                                shutil.copytree(str(p_item), str(m_item))
                            except Exception:
                                pass
        except Exception as e:
            logger.debug(f"Sync error: {e}")

    def list_exams(self) -> List[Dict[str, Any]]:
        """List all saved exams sorted by timestamp descending (newest first)."""
        self._sync_folders_and_indices()

        index_file = self._get_index_path(self.primary_dir)
        exams: List[Dict[str, Any]] = []

        if index_file.exists():
            try:
                with open(index_file, "r", encoding="utf-8") as f:
                    exams = json.load(f)
            except Exception as e:
                logger.error(f"Error reading primary saved_exams.json: {e}")

        # Rebuild or merge from filesystem if needed
        fs_exams = self._rebuild_index_from_fs(self.primary_dir)
        if not exams:
            exams = fs_exams
        elif fs_exams:
            known_ids = {e.get("id") for e in exams}
            for fe in fs_exams:
                if fe.get("id") not in known_ids:
                    exams.append(fe)

        # Sort descending by timestamp
        exams.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        # Update index on disk
        self._write_index(self.primary_dir, exams)
        if self.mirror_dir != self.primary_dir and self.mirror_dir.exists():
            self._write_index(self.mirror_dir, exams)

        return exams

    def get_exam(self, exam_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve full details of a saved exam by its ID."""
        exam_dir = self.primary_dir / "saved" / exam_id
        if not exam_dir.exists() and self.mirror_dir.exists():
            exam_dir = self.mirror_dir / "saved" / exam_id

        manifest_file = exam_dir / "manifest.json"
        if manifest_file.exists():
            try:
                with open(manifest_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to read exam manifest {manifest_file}: {e}")

        # Fallback to index search
        for ex in self.list_exams():
            if ex.get("id") == exam_id:
                return ex

        return None

    def save_exam(self, data: Dict[str, Any], source_audio_dir: Optional[str] = None) -> Dict[str, Any]:
        """Save an exam record, persisting texts, SSML, and any synthesized audio."""
        exam_id = data.get("id")
        now = datetime.now()
        timestamp = int(now.timestamp())

        if not exam_id:
            time_slug = now.strftime("%Y%m%d_%H%M%S")
            exam_id = f"exam_{time_slug}_{uuid.uuid4().hex[:6]}"

        title = (data.get("title") or data.get("filename") or f"Listening Sınavı {now.strftime('%d.%m.%Y %H:%M')}").strip()
        created_at = data.get("created_at") or now.strftime("%d.%m.%Y %H:%M")
        raw_text = data.get("raw_text") or data.get("text") or ""
        ssml = data.get("ssml") or ""
        audit_md = data.get("audit_markdown") or ""
        engine = data.get("engine") or "edge"
        voices = data.get("voices") or {}
        rate = str(data.get("rate") or "0.75")
        questions = data.get("questions") or []
        has_audio = bool(data.get("has_audio", False))
        duration_ms = int(data.get("total_duration_ms") or data.get("duration_ms") or 0)

        # Prepare folder in primary dir
        save_folder = self.primary_dir / "saved" / exam_id
        save_folder.mkdir(parents=True, exist_ok=True)

        copy_from_current = bool(data.get("copy_from_current", False))
        source_exam_id = data.get("source_exam_id")
        explicit_has_audio = data.get("has_audio")

        # Audio file copying logic
        if copy_from_current:
            # Case 1: Active synthesis requested to be saved
            src_path = Path(source_audio_dir) if source_audio_dir else None
            if src_path and src_path.exists():
                src_master = src_path / "listening_exam_master.mp3"
                if src_master.exists():
                    shutil.copy2(str(src_master), str(save_folder / "listening_exam_master.mp3"))

                src_zip = src_path / "listening_exam_audio.zip"
                if src_zip.exists():
                    shutil.copy2(str(src_zip), str(save_folder / "listening_exam_audio.zip"))

                for q_file in src_path.glob("q*.mp3"):
                    shutil.copy2(str(q_file), str(save_folder / q_file.name))
        elif source_exam_id and source_exam_id != exam_id:
            # Case 2: Save as new copy from an existing exam's assets
            src_saved_folder = self.primary_dir / "saved" / source_exam_id
            if not src_saved_folder.exists() and self.mirror_dir.exists():
                src_saved_folder = self.mirror_dir / "saved" / source_exam_id
            if src_saved_folder.exists():
                for a_file in ["listening_exam_master.mp3", "listening_exam_audio.zip"]:
                    if (src_saved_folder / a_file).exists():
                        shutil.copy2(str(src_saved_folder / a_file), str(save_folder / a_file))
                for q_file in src_saved_folder.glob("q*.mp3"):
                    shutil.copy2(str(q_file), str(save_folder / q_file.name))
        elif explicit_has_audio is False:
            # Case 3: Explicitly draft/no audio; clear any stale audio in save_folder
            for f_name in ["listening_exam_master.mp3", "listening_exam_audio.zip"]:
                f_p = save_folder / f_name
                if f_p.exists():
                    try:
                        f_p.unlink()
                    except OSError:
                        pass
            for q_f in save_folder.glob("q*.mp3"):
                try:
                    q_f.unlink()
                except OSError:
                    pass
        elif source_audio_dir and explicit_has_audio is True:
            # Case 4: Explicit has_audio=True and source_audio_dir provided
            src_path = Path(source_audio_dir)
            if src_path.exists():
                src_master = src_path / "listening_exam_master.mp3"
                if src_master.exists():
                    shutil.copy2(str(src_master), str(save_folder / "listening_exam_master.mp3"))
                src_zip = src_path / "listening_exam_audio.zip"
                if src_zip.exists():
                    shutil.copy2(str(src_zip), str(save_folder / "listening_exam_audio.zip"))
                for q_file in src_path.glob("q*.mp3"):
                    shutil.copy2(str(q_file), str(save_folder / q_file.name))

        # Determine audio status based on master file existence
        has_audio = (save_folder / "listening_exam_master.mp3").exists()
        master_url = f"/output/emretts/saved/{exam_id}/listening_exam_master.mp3" if has_audio else None
        zip_url = f"/output/emretts/saved/{exam_id}/listening_exam_audio.zip" if (save_folder / "listening_exam_audio.zip").exists() else None

        # Rewrite URLs for questions if audio is present
        updated_questions = []
        for q in questions:
            q_copy = dict(q)
            q_file = q.get("filename") or q.get("audio_filename")
            if not q_file:
                idx = q.get("index", 0)
                clean = q.get("clean_text") or q.get("text") or f"q{idx}"
                import re
                slug = re.sub(r'[^a-zA-Z0-9]+', '_', clean[:25].lower()).strip('_')
                q_file = f"q{idx:02d}_{slug}.mp3"
            q_copy["filename"] = q_file

            local_q_path = save_folder / q_file
            if local_q_path.exists():
                q_copy["audio_url"] = f"/output/emretts/saved/{exam_id}/{q_file}"
                has_audio = True
            elif q.get("audio_url") and has_audio:
                q_copy["audio_url"] = q["audio_url"]
            else:
                q_copy["audio_url"] = None

            updated_questions.append(q_copy)

        # Build full exam record
        exam_record: Dict[str, Any] = {
            "id": exam_id,
            "title": title,
            "filename": data.get("filename") or title,
            "created_at": created_at,
            "timestamp": timestamp,
            "engine": engine,
            "voices": voices,
            "rate": rate,
            "question_count": len(updated_questions),
            "duration_ms": duration_ms,
            "has_audio": has_audio,
            "master_url": master_url,
            "zip_url": zip_url,
            "raw_text": raw_text,
            "ssml": ssml,
            "audit_markdown": audit_md,
            "questions": updated_questions
        }

        # Write manifest, ssml, and text files to save folder
        with open(save_folder / "manifest.json", "w", encoding="utf-8") as f:
            json.dump(exam_record, f, ensure_ascii=False, indent=2)

        if ssml:
            with open(save_folder / "exam.ssml", "w", encoding="utf-8") as f:
                f.write(ssml)

        if raw_text:
            with open(save_folder / "exam_text.txt", "w", encoding="utf-8") as f:
                f.write(raw_text)

        # Mirror entire folder to mirror directories
        for target_dir in self._get_target_dirs():
            if target_dir != self.primary_dir:
                try:
                    mirror_save_folder = target_dir / "saved" / exam_id
                    mirror_save_folder.mkdir(parents=True, exist_ok=True)
                    for item in save_folder.iterdir():
                        if item.is_file():
                            shutil.copy2(str(item), str(mirror_save_folder / item.name))
                except Exception as e:
                    logger.warning(f"Failed to mirror exam folder to {target_dir}: {e}")

        # Update index in all directories
        self._update_index(exam_record)

        return exam_record

    def delete_exam(self, exam_id: str) -> bool:
        """Delete saved exam from primary and mirror storage."""
        deleted = False
        for target_dir in self._get_target_dirs():
            save_folder = target_dir / "saved" / exam_id
            if save_folder.exists():
                try:
                    shutil.rmtree(str(save_folder), ignore_errors=True)
                    deleted = True
                except Exception as e:
                    logger.error(f"Error removing exam dir {save_folder}: {e}")

            # Remove from index
            index_path = self._get_index_path(target_dir)
            if index_path.exists():
                try:
                    with open(index_path, "r", encoding="utf-8") as f:
                        records = json.load(f)
                    filtered = [r for r in records if r.get("id") != exam_id]
                    self._write_index(target_dir, filtered)
                except Exception as e:
                    logger.error(f"Error updating index {index_path}: {e}")

        return deleted

    def _update_index(self, record: Dict[str, Any]):
        """Insert or replace record in index files of all target directories."""
        for target_dir in self._get_target_dirs():
            index_path = self._get_index_path(target_dir)
            records: List[Dict[str, Any]] = []
            if index_path.exists():
                try:
                    with open(index_path, "r", encoding="utf-8") as f:
                        records = json.load(f)
                except Exception:
                    records = []

            # Replace if already exists or prepend
            records = [r for r in records if r.get("id") != record.get("id")]
            records.insert(0, record)
            records.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
            self._write_index(target_dir, records)

    def _write_index(self, target_dir: Path, records: List[Dict[str, Any]]):
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            index_path = self._get_index_path(target_dir)
            with open(index_path, "w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Failed to write index to {target_dir}: {e}")

    def _rebuild_index_from_fs(self, base_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Reconstruct index by inspecting subfolders under saved/."""
        target = base_dir or self.primary_dir
        saved_dir = target / "saved"

        if not saved_dir.exists():
            return []

        exams = []
        for folder in saved_dir.iterdir():
            if folder.is_dir():
                manifest = folder / "manifest.json"
                if manifest.exists():
                    try:
                        with open(manifest, "r", encoding="utf-8") as f:
                            exams.append(json.load(f))
                    except Exception:
                        pass

        exams.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        if exams:
            self._write_index(target, exams)
        return exams
