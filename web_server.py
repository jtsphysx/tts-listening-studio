#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight Local Web Server & API for TTS Studio.
Provides UI dashboard, REST API endpoints, and file downloads.
"""

import os
import sys
import json
import shutil
import logging
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

# Ensure UTF-8 output encoding on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

from tts_engine import (
    AudioComposer,
    BatchProcessor,
    WhisperVerifier,
    SynthesisConfig,
    OfflineSapiTTS,
    NeuralEdgeTTS,
    PiperTTS,
    SSMLProcessor,
    raw_questions_to_ssml,
    parse_ssml_for_synthesis,
    EmreTTSAgent,
    SavedExamManager
)

logger = logging.getLogger("tts_web_server")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).parent.resolve()
WEB_DIR = BASE_DIR / "web"
_env_data_dir = os.environ.get("DATA_DIR")
OUTPUT_DIR = Path(_env_data_dir).resolve() if _env_data_dir else (BASE_DIR / "output")
PRESETS_DIR = BASE_DIR / "presets"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

composer = AudioComposer()
ssml_processor = SSMLProcessor(
    offline_provider=composer.offline_provider,
    edge_provider=composer.edge_provider,
    piper_provider=composer.piper_provider
)
saved_manager = SavedExamManager(primary_dir=OUTPUT_DIR / "emretts")
verifier_cached = None


def get_verifier():
    global verifier_cached
    if verifier_cached is None:
        verifier_cached = WhisperVerifier(model_name="tiny")
    return verifier_cached


class TTSStudioRequestHandler(SimpleHTTPRequestHandler):
    """Custom HTTP handler serving web static files and TTS REST API."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.serve_file(WEB_DIR / "index.html", "text/html")
        elif path in ("/health", "/api/health"):
            offline_ok = OfflineSapiTTS.is_available()
            piper_ok = PiperTTS.is_available()
            self.send_json_response(200, {
                "status": "ok",
                "platform": sys.platform,
                "cloud_mode": not offline_ok,
                "default_engine": "edge" if not offline_ok else "offline",
                "engines": {
                    "edge": True,
                    "offline": offline_ok,
                    "piper": piper_ok
                }
            })
        elif path == "/style.css":
            self.serve_file(WEB_DIR / "style.css", "text/css")
        elif path == "/app.js":
            self.serve_file(WEB_DIR / "app.js", "application/javascript")
        elif path.startswith("/presets/"):
            rel_path = path.lstrip("/")
            file_path = BASE_DIR / rel_path
            mime = "application/xml" if file_path.suffix == ".ssml" else "text/plain; charset=utf-8"
            self.serve_file(file_path, mime)
        elif path.startswith("/output/"):
            rel_path = path.lstrip("/")
            sub_after_output = rel_path[len("output/"):]
            file_path = OUTPUT_DIR / sub_after_output
            if not file_path.exists():
                file_path = BASE_DIR / rel_path
            if not file_path.exists():
                # Fallback to mirror storage or other known locations
                if rel_path.startswith("output/emretts"):
                    try:
                        sub_rel = Path(rel_path).relative_to("output/emretts")
                        candidate = saved_manager.mirror_dir / sub_rel
                        if candidate.exists():
                            file_path = candidate
                    except Exception:
                        pass
                if sys.platform == "win32":
                    if not file_path.exists():
                        cand_dist = Path(r"C:\Users\ASUS\colab\dist\TTS_Studio\_internal") / rel_path
                        if cand_dist.exists():
                            file_path = cand_dist
                    if not file_path.exists():
                        cand_dev = Path(r"C:\Users\ASUS\colab") / rel_path
                        if cand_dev.exists():
                            file_path = cand_dev

            ext = file_path.suffix.lower()
            mime_map = {
                ".mp3": "audio/mpeg",
                ".wav": "audio/wav",
                ".zip": "application/zip",
                ".ssml": "application/xml; charset=utf-8",
                ".xml": "application/xml; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".txt": "text/plain; charset=utf-8"
            }
            mime = mime_map.get(ext, "application/octet-stream")
            as_att = file_path.name if ext in [".zip", ".ssml"] else None
            self.serve_file(file_path, mime, as_attachment=as_att)
        elif path == "/download_notebook":
            nb_path = BASE_DIR / "Local_Colab_TTS_Whisper_Studio.ipynb"
            self.serve_file(nb_path, "application/json", as_attachment="Local_Colab_TTS_Whisper_Studio.ipynb")
        elif path == "/api/voices":
            qs = urllib.parse.parse_qs(parsed.query)
            engine_name = qs.get("engine", ["offline"])[0]
            if engine_name == "edge":
                provider = composer.edge_provider
            elif engine_name == "piper":
                provider = composer.piper_provider
            else:
                provider = composer.offline_provider
            try:
                voices = provider.get_voices()
                resp = {
                    "engine": engine_name,
                    "voices": [
                        {
                            "id": v.id,
                            "name": v.name,
                            "language": v.language,
                            "gender": v.gender,
                            "is_offline": v.is_offline,
                            "description": v.description
                        }
                        for v in voices
                    ]
                }
                self.send_json_response(200, resp)
            except Exception as e:
                self.send_json_response(500, {"error": str(e)})
        elif path == "/api/saved_exams":
            qs = urllib.parse.parse_qs(parsed.query)
            exam_id = qs.get("id", [None])[0]
            if exam_id:
                exam = saved_manager.get_exam(exam_id)
                if exam:
                    self.send_json_response(200, {"success": True, "exam": exam})
                else:
                    self.send_json_response(404, {"error": "Exam not found"})
            else:
                exams = saved_manager.list_exams()
                self.send_json_response(200, {"success": True, "exams": exams})
        elif path == "/api/open_folder":
            qs = urllib.parse.parse_qs(parsed.query)
            target = qs.get("target", ["output"])[0]
            folder_to_open = OUTPUT_DIR
            if target == "ssml":
                folder_to_open = OUTPUT_DIR / "ssml"
            elif target == "emretts":
                folder_to_open = OUTPUT_DIR / "emretts"
            elif target == "saved":
                folder_to_open = OUTPUT_DIR / "emretts" / "saved"
            folder_to_open.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                try:
                    os.startfile(str(folder_to_open))
                except Exception as e:
                    pass
            self.send_json_response(200, {"success": True, "path": str(folder_to_open)})
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        try:
            data = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            self.send_json_response(400, {"error": "Invalid JSON body"})
            return

        if path == "/api/synthesize":
            self.handle_synthesize(data)
        elif path == "/api/batch":
            self.handle_batch(data)
        elif path == "/api/verify":
            self.handle_verify(data)
        elif path == "/api/ssml/convert":
            self.handle_ssml_convert(data)
        elif path == "/api/ssml/parse":
            self.handle_ssml_parse(data)
        elif path == "/api/ssml/synthesize":
            self.handle_ssml_synthesize(data)
        elif path == "/api/emretts/parse":
            self.handle_emretts_parse(data)
        elif path == "/api/emretts/synthesize":
            self.handle_emretts_synthesize(data)
        elif path == "/api/saved_exams":
            self.handle_save_exam(data)
        elif path == "/api/saved_exams/delete":
            self.handle_delete_exam(data)
        else:
            self.send_json_response(404, {"error": "Endpoint not found"})

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/saved_exams":
            qs = urllib.parse.parse_qs(parsed.query)
            exam_id = qs.get("id", [""])[0]
            if not exam_id:
                try:
                    content_length = int(self.headers.get("Content-Length", 0))
                    if content_length > 0:
                        body = self.rfile.read(content_length)
                        data = json.loads(body.decode("utf-8"))
                        exam_id = data.get("id", "")
                except Exception:
                    pass
            if not exam_id:
                self.send_json_response(400, {"error": "Missing exam id parameter"})
                return
            ok = saved_manager.delete_exam(exam_id)
            self.send_json_response(200, {"success": ok, "deleted_id": exam_id})
        else:
            self.send_json_response(404, {"error": "Endpoint not found"})

    def handle_synthesize(self, data: dict):
        text = data.get("text", "").strip()
        if not text:
            self.send_json_response(400, {"error": "Text cannot be empty."})
            return

        config = SynthesisConfig(
            engine_name=data.get("engine", "offline"),
            voice=data.get("voice"),
            rate=int(data.get("rate", 175)),
            word_pause_ms=int(data.get("word_pause_ms", 0)),
            sentence_pause_ms=int(data.get("sentence_pause_ms", 600)),
            audio_format="mp3"
        )

        out_filename = "synthesized_speech.mp3"
        out_path = str(OUTPUT_DIR / out_filename)

        try:
            actual_path, dur_ms, words = composer.compose_speech(text, out_path, config)
            self.send_json_response(200, {
                "success": True,
                "audio_url": f"/output/{out_filename}?t={int(os.path.getmtime(actual_path))}",
                "audio_path": actual_path,
                "duration_ms": dur_ms,
                "word_count": words,
                "engine": config.engine_name
            })
        except Exception as e:
            logger.exception("Synthesis error")
            self.send_json_response(500, {"error": str(e)})

    def handle_batch(self, data: dict):
        texts = data.get("texts", [])
        if not texts:
            self.send_json_response(400, {"error": "No texts provided for batch generation."})
            return

        config = SynthesisConfig(
            engine_name=data.get("engine", "offline"),
            voice=data.get("voice"),
            rate=int(data.get("rate", 175)),
            word_pause_ms=int(data.get("word_pause_ms", 0)),
            sentence_pause_ms=int(data.get("sentence_pause_ms", 600)),
            audio_format="mp3"
        )

        inter_pause = int(data.get("inter_item_pause_ms", 1500))
        verify = bool(data.get("verify_with_whisper", False))
        verifier = get_verifier() if verify else None

        batch_processor = BatchProcessor(composer=composer, verifier=verifier)
        batch_out_dir = str(OUTPUT_DIR / "batch")

        try:
            result = batch_processor.process_texts(
                texts=texts,
                output_dir=batch_out_dir,
                config=config,
                inter_item_pause_ms=inter_pause,
                create_master=True,
                create_zip=True,
                verify_with_whisper=verify
            )

            resp_items = []
            for it in result.items:
                resp_items.append({
                    "index": it.index,
                    "text": it.text,
                    "audio_filename": it.audio_filename,
                    "audio_url": f"/output/batch/{it.audio_filename}",
                    "duration_ms": it.duration_ms,
                    "word_count": it.word_count,
                    "transcription": it.transcription,
                    "wer": it.wer_score,
                    "verified": it.verified
                })

            self.send_json_response(200, {
                "success": True,
                "total_items": result.total_items,
                "total_duration_ms": result.total_duration_ms,
                "zip_url": "/output/batch/final_set_audio.zip",
                "master_url": "/output/batch/final_set_master.mp3",
                "items": resp_items
            })
        except Exception as e:
            logger.exception("Batch processing error")
            self.send_json_response(500, {"error": str(e)})

    def handle_verify(self, data: dict):
        audio_path = data.get("audio_path")
        ref_text = data.get("reference_text", "")
        model_name = data.get("model", "tiny")
        audio_url = None

        # Check for base64 encoded audio upload
        if "audio_base64" in data and data["audio_base64"]:
            import base64
            raw_b64 = data["audio_base64"]
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                audio_bytes = base64.b64decode(raw_b64)
                filename = data.get("filename", "uploaded_audio.mp3")
                uploads_dir = OUTPUT_DIR / "uploads"
                uploads_dir.mkdir(parents=True, exist_ok=True)
                saved_path = uploads_dir / filename
                with open(saved_path, "wb") as f:
                    f.write(audio_bytes)
                audio_path = str(saved_path)
                audio_url = f"/output/uploads/{filename}"
            except Exception as e:
                self.send_json_response(400, {"error": f"Failed to decode audio base64 payload: {e}"})
                return

        if not audio_path or not os.path.exists(audio_path):
            self.send_json_response(400, {"error": f"Audio file not found: {audio_path}"})
            return

        try:
            v = WhisperVerifier(model_name=model_name)
            res = v.verify_audio(audio_path, reference_text=ref_text)
            if audio_url:
                res["audio_url"] = audio_url
            self.send_json_response(200, res)
        except Exception as e:
            logger.exception("Whisper verification error")
            self.send_json_response(500, {"error": str(e)})

    def handle_ssml_convert(self, data: dict):
        text = data.get("text", "").strip()
        rate = str(data.get("rate", "0.95"))
        intro_break = str(data.get("intro_break", "1s"))
        answer_break_seconds = float(data.get("answer_break_seconds", 20.0))
        inter_voice_break = str(data.get("inter_voice_break", "1s"))
        voice1 = str(data.get("voice1", "en-US-GuyNeural"))
        voice2 = str(data.get("voice2", "en-US-JennyNeural"))
        voice3 = str(data.get("voice3", "en-GB-RyanNeural"))

        try:
            ssml = ssml_processor.convert_to_ssml(
                raw_text=text,
                prosody_rate=rate,
                intro_break=intro_break,
                answer_break_sec=answer_break_seconds,
                inter_voice_break=inter_voice_break,
                voice1=voice1,
                voice2=voice2,
                voice3=voice3
            )
            rate_factor, questions = parse_ssml_for_synthesis(ssml)
            self.send_json_response(200, {
                "success": True,
                "ssml": ssml,
                "prosody_rate": rate_factor,
                "total_questions": len(questions),
                "questions": [
                    {
                        "index": q["index"],
                        "clean_text": q["clean_text"],
                        "silence_ms": q["total_silence_ms"],
                        "voice_segments": q.get("voice_segments", [])
                    }
                    for q in questions
                ]
            })
        except Exception as e:
            logger.exception("SSML conversion error")
            self.send_json_response(500, {"error": str(e)})

    def handle_ssml_parse(self, data: dict):
        ssml = data.get("ssml", "").strip()
        if not ssml:
            self.send_json_response(400, {"error": "SSML content cannot be empty."})
            return

        try:
            rate_factor, questions = parse_ssml_for_synthesis(ssml)
            exam_qs = [q for q in questions if not q.get("is_intro") and not q.get("is_outro")]
            self.send_json_response(200, {
                "success": True,
                "prosody_rate": rate_factor,
                "total_questions": len(exam_qs) or len(questions),
                "questions": [
                    {
                        "index": q["index"],
                        "title": q.get("title", f"Soru {q['index']}"),
                        "clean_text": q["clean_text"],
                        "silence_ms": q["total_silence_ms"],
                        "voice_segments": q.get("voice_segments", []),
                        "is_intro": q.get("is_intro", False),
                        "is_outro": q.get("is_outro", False)
                    }
                    for q in questions
                ]
            })
        except Exception as e:
            logger.exception("SSML parse error")
            self.send_json_response(500, {"error": str(e)})

    def handle_ssml_synthesize(self, data: dict):
        ssml = data.get("ssml", "").strip()
        if not ssml:
            self.send_json_response(400, {"error": "SSML content cannot be empty."})
            return

        config = SynthesisConfig(
            engine_name=data.get("engine", "offline"),
            voice=data.get("voice") or None,
            rate=int(data.get("rate", 175)),
            audio_format="mp3"
        )

        ssml_out_dir = str(OUTPUT_DIR / "ssml")

        try:
            res = ssml_processor.synthesize_ssml(
                ssml_text=ssml,
                output_dir=ssml_out_dir,
                config=config,
                create_master=True,
                create_zip=True
            )
            self.send_json_response(200, res)
        except ValueError as ve:
            self.send_json_response(400, {"error": str(ve)})
        except Exception as e:
            logger.exception("SSML synthesis error")
            self.send_json_response(500, {"error": str(e)})

    def handle_emretts_parse(self, data: dict):
        engine = data.get("engine", "edge")
        rate = str(data.get("rate", "0.75"))
        custom_voices = {}
        if data.get("voice1"): custom_voices[1] = data["voice1"]
        if data.get("voice2"): custom_voices[2] = data["voice2"]
        if data.get("voice3"): custom_voices[3] = data["voice3"]

        agent = EmreTTSAgent(engine=engine, rate=rate, custom_voices=custom_voices)

        use_sample = bool(data.get("use_sample", False))
        file_base64 = data.get("file_base64")
        filename = data.get("filename", "Exam_Document")
        raw_text = data.get("text", "").strip()

        try:
            if use_sample:
                sample_path = BASE_DIR / "presets" / "ORNEK_madde22.docx"
                if not sample_path.exists():
                    sample_path = BASE_DIR / "extracted_agent" / "Listening-Ses-Ajani" / "input" / "ORNEK_madde22.docx"
                res = agent.parse_docx(str(sample_path))
                filename = "ORNEK_madde22.docx"
            elif file_base64:
                import base64
                raw_b64 = file_base64
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                file_bytes = base64.b64decode(raw_b64)
                if filename.lower().endswith(".docx"):
                    res = agent.parse_docx(file_bytes)
                else:
                    try:
                        text_str = file_bytes.decode("utf-8")
                    except UnicodeDecodeError:
                        text_str = file_bytes.decode("cp1254", errors="replace")
                    res = agent.parse_text(text_str)
            elif raw_text:
                res = agent.parse_text(raw_text)
            else:
                self.send_json_response(400, {"error": "Lütfen bir dosya yükleyin veya metin girin."})
                return

            audit_md = agent.generate_audit_markdown(res, title=filename)
            res["audit_markdown"] = audit_md
            res["filename"] = filename
            self.send_json_response(200, res)
        except Exception as e:
            logger.exception("EmreTTS parse error")
            self.send_json_response(500, {"error": str(e)})

    def handle_emretts_synthesize(self, data: dict):
        ssml = data.get("ssml", "").strip()
        if not ssml:
            self.send_json_response(400, {"error": "SSML içeriği boş olamaz."})
            return

        engine = data.get("engine", "edge")
        voice = data.get("voice") or data.get("voice1") or None
        rate_val = int(data.get("rate_val", 175))

        config = SynthesisConfig(
            engine_name=engine,
            voice=voice,
            rate=rate_val,
            audio_format="mp3"
        )

        emretts_out_dir = str(OUTPUT_DIR / "emretts")
        os.makedirs(emretts_out_dir, exist_ok=True)

        try:
            res = ssml_processor.synthesize_ssml(
                ssml_text=ssml,
                output_dir=emretts_out_dir,
                config=config,
                create_master=True,
                create_zip=True
            )
            import time
            ts = int(time.time())
            if res.get("master_url"):
                res["master_url"] += f"?t={ts}"
            if res.get("zip_url"):
                res["zip_url"] += f"?t={ts}"
            for q in res.get("questions", []):
                if q.get("audio_url"):
                    q["audio_url"] += f"?t={ts}"

            # Mirror active synthesis to dist output folder on Windows if distinct and exists
            if sys.platform == "win32":
                dist_dir = Path(r"C:\Users\ASUS\colab\dist\TTS_Studio\_internal\output\emretts")
                if dist_dir.parent.parent.exists() and dist_dir.resolve() != Path(emretts_out_dir).resolve():
                    dist_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        for f_name in ["listening_exam_master.mp3", "listening_exam_audio.zip", "exam.ssml", "manifest.json"]:
                            src_f = Path(emretts_out_dir) / f_name
                            if src_f.exists():
                                shutil.copy2(str(src_f), str(dist_dir / f_name))
                        for q_f in Path(emretts_out_dir).glob("q*.mp3"):
                            shutil.copy2(str(q_f), str(dist_dir / q_f.name))
                    except Exception as me:
                        logger.debug(f"Mirroring synthesis to dist failed: {me}")

            self.send_json_response(200, res)
        except ValueError as ve:
            self.send_json_response(400, {"error": str(ve)})
        except Exception as e:
            logger.exception("EmreTTS synthesis error")
            self.send_json_response(500, {"error": str(e)})

    def handle_save_exam(self, data: dict):
        try:
            source_audio_dir = str(OUTPUT_DIR / "emretts")
            record = saved_manager.save_exam(data, source_audio_dir=source_audio_dir)
            self.send_json_response(200, {"success": True, "exam": record})
        except Exception as e:
            logger.exception("Save exam error")
            self.send_json_response(500, {"error": str(e)})

    def handle_delete_exam(self, data: dict):
        exam_id = data.get("id", "").strip()
        if not exam_id:
            self.send_json_response(400, {"error": "Missing exam id."})
            return
        ok = saved_manager.delete_exam(exam_id)
        self.send_json_response(200, {"success": ok, "deleted_id": exam_id})

    def serve_file(self, file_path: Path, content_type: str, as_attachment: str = None):
        if not file_path.exists():
            self.send_error(404, "File not found")
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file_path.stat().st_size))
        if as_attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{as_attachment}"')
        self.end_headers()

        with open(file_path, "rb") as f:
            self.wfile.write(f.read())

    def send_json_response(self, status: int, data: dict):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def run(host: str = None, port: int = None):
    if host is None:
        host = os.environ.get("HOST", "0.0.0.0")
    if port is None:
        port = int(os.environ.get("PORT", 8080))
    server = ThreadingHTTPServer((host, port), TTSStudioRequestHandler)
    print("=" * 65)
    print(f"🚀 TTS AUDIO STUDIO WEB APP RUNNING")
    print(f"🌐 Local URL    : http://localhost:{port}/")
    print(f"🌐 Network Bind : http://{host}:{port}/")
    print(f"📁 Root Path    : {BASE_DIR}")
    print(f"💾 Output Path  : {OUTPUT_DIR}")
    print("=" * 65)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
        server.server_close()


if __name__ == "__main__":
    cli_port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8080))
    cli_host = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("HOST", "0.0.0.0")
    run(host=cli_host, port=cli_port)
