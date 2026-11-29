"""Unit and Integration tests for Emre-TTS Agent and /emretts workflow.
"""

import os
import io
import json
import pytest
from pathlib import Path

from tts_engine import (
    EmreTTSAgent,
    normalize_exam_text,
    SynthesisConfig,
    SSMLProcessor,
    AudioComposer
)
from tts_engine.ssml_processor import parse_ssml_for_synthesis

BASE_DIR = Path(__file__).parent.parent.resolve()
SAMPLE_DOCX = BASE_DIR / "presets" / "ORNEK_madde22.docx"
if not SAMPLE_DOCX.exists():
    SAMPLE_DOCX = BASE_DIR / "extracted_agent" / "Listening-Ses-Ajani" / "input" / "ORNEK_madde22.docx"


class TestEmreTTSAgentParsing:
    """Test Word document and Markdown/Text parsing logic."""

    def test_normalize_exam_text(self):
        # Sgt. -> Sergeant
        assert "Sergeant" in normalize_exam_text("The captain told Sgt. Miller to report.")
        # 9.00 -> 9
        assert "at 9 in the morning" == normalize_exam_text("at 9.00 in the morning")
        assert "at 5 in the evening" == normalize_exam_text("at 5.00 in the evening")

    def test_parse_docx_sample(self):
        agent = EmreTTSAgent(engine="edge", rate="0.75")
        res = agent.parse_docx(str(SAMPLE_DOCX))

        assert res["success"] is True
        assert res["items_count"] == 3
        assert len(res["warnings"]) == 0

        # Verify SSML structure
        ssml = res["ssml"]
        assert "<speak>" in ssml
        assert "</speak>" in ssml
        assert '<prosody rate="0.75">' in ssml
        assert 'en-US-GuyNeural' in ssml
        assert 'en-US-JennyNeural' in ssml
        assert 'en-GB-RyanNeural' in ssml

        # Verify pause rules
        assert '<break time="5s"/>' in ssml
        assert '<break time="1s"/>' in ssml
        # Question 22 has 3 voices
        assert "Did you choose any of the items in the list?" in ssml
        assert "Yes, I chose two items." in ssml
        assert "What did the woman finally make?" in ssml

        # Check audit table
        audit = res["audit_table"]
        assert len(audit) >= 5

        # Check question 22 entries in audit table
        q22_rows = [r for r in audit if r["item"] == 22]
        assert len(q22_rows) == 3
        assert q22_rows[0]["voice_label"] == "Ses 1"
        assert q22_rows[1]["voice_label"] == "Ses 2"
        assert q22_rows[2]["voice_label"] == "Ses 3"

    def test_parse_text_markdown(self):
        agent = EmreTTSAgent(engine="edge", rate="0.75")
        sample_md = """
Directions for items 1 to 24. Listen carefully.
21- Hello world.
22- Did you choose? **Yes I did.** *What was it?*
23- Final question.
THIS IS THE END OF THE LISTENING PART OF THE TEST.
"""
        res = agent.parse_text(sample_md)
        assert res["success"] is True
        assert res["items_count"] == 3

        # Test SSML processor can parse the resulting SSML
        rate_factor, questions = parse_ssml_for_synthesis(res["ssml"])
        assert rate_factor == 0.75
        assert len(questions) == 5  # Intro, 3 questions, Outro

        q22 = [q for q in questions if q["index"] == 22][0]
        assert len(q22["voice_segments"]) == 3
        assert q22["voice_segments"][0]["voice_id"] == 1
        assert q22["voice_segments"][1]["voice_id"] == 2
        assert q22["voice_segments"][2]["voice_id"] == 3

    def test_bold_italic_conflict_warning(self):
        agent = EmreTTSAgent(engine="edge")
        text_with_conflict = """
21- This is normal text.
***This is both bold and italic.***
"""
        res = agent.parse_text(text_with_conflict)
        assert len(res["warnings"]) > 0
        assert any("BOLD+ITALIC" in w for w in res["warnings"])

    def test_unnumbered_questions_parsing(self):
        agent = EmreTTSAgent(engine="edge")
        text = """This is statement one.
**Response one.**
*Question one?*

This is statement two.
**Response two.**
*Question two?*"""
        res = agent.parse_text(text)
        assert res["success"] is True
        assert res["items_count"] == 2
        items = [r["item"] for r in res["audit_table"] if r["item"] != "Yapısal"]
        assert 1 in items
        assert 2 in items

    def test_question_numbering_formats(self):
        agent = EmreTTSAgent(engine="edge")
        text = """1) First question.
Question 2: Second question.
Item 3. Third question.
(4) Fourth question.
Madde 5- Fifth question."""
        res = agent.parse_text(text)
        assert res["success"] is True
        assert res["items_count"] == 5
        items = sorted(list({r["item"] for r in res["audit_table"] if isinstance(r["item"], int)}))
        assert items == [1, 2, 3, 4, 5]

    def test_intra_sentence_split_warning(self):
        agent = EmreTTSAgent(engine="edge")
        text = "21- The captain told **the sergeant** to report immediately."
        res = agent.parse_text(text)
        assert len(res["warnings"]) > 0
        assert any("ORTASI BÖLÜNMÜŞ CÜMLE" in w for w in res["warnings"])

    def test_legacy_speaker_labels_warning(self):
        agent = EmreTTSAgent(engine="edge")
        text = "21- Man: Are you ready today?\nWoman: Yes I am."
        res = agent.parse_text(text)
        assert len(res["warnings"]) > 0
        assert any("ESKİ KALIP TESPİT EDİLDİ" in w for w in res["warnings"])

    def test_no_double_xml_escaping(self):
        agent = EmreTTSAgent(engine="edge")
        text = "21- Fish &amp; Chips and Jack & Jill."
        res = agent.parse_text(text)
        assert "&amp;amp;" not in res["ssml"]
        assert "Fish &amp; Chips and Jack &amp; Jill." in res["ssml"]

    def test_table_parsing_in_docx(self):
        import docx
        doc = docx.Document()
        tbl = doc.add_table(rows=2, cols=1)
        tbl.cell(0, 0).paragraphs[0].text = "21- Question inside table cell."
        tbl.cell(1, 0).paragraphs[0].text = "22- Second question inside table."
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)

        agent = EmreTTSAgent(engine="edge")
        res = agent.parse_docx(buf)
        assert res["success"] is True
        assert res["items_count"] == 2

    def test_generate_audit_markdown(self):
        agent = EmreTTSAgent(engine="edge")
        res = agent.parse_docx(str(SAMPLE_DOCX))
        md = agent.generate_audit_markdown(res, title="Test_Report")

        assert "# Biçim Denetim Raporu: Test_Report" in md
        assert "Madde Sayısı: **3**" in md
        assert "| Madde | Ses | Seslendirici | Biçim | Metin" in md
        assert "en-US-GuyNeural" in md
        assert "en-US-JennyNeural" in md
        assert "en-GB-RyanNeural" in md


class TestEmreTTSWebServerEndpoints:
    """Test API endpoints /api/emretts/parse and /api/emretts/synthesize."""

    @pytest.fixture
    def client(self):
        import urllib.request
        import threading
        from web_server import TTSStudioRequestHandler
        from http.server import HTTPServer

        server = HTTPServer(('127.0.0.1', 0), TTSStudioRequestHandler)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{port}"
        server.shutdown()

    def test_api_open_folder_emretts(self, client):
        import urllib.request
        url = f"{client}/api/open_folder?target=emretts"
        with urllib.request.urlopen(url) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["success"] is True
            assert data["path"].replace("/", "\\").endswith(r"output\emretts")

    def test_api_emretts_parse_sample(self, client):
        import urllib.request
        url = f"{client}/api/emretts/parse"
        payload = json.dumps({"use_sample": True, "engine": "edge"}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})

        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["success"] is True
            assert data["items_count"] == 3
            assert "<speak>" in data["ssml"]
            assert len(data["audit_table"]) >= 5
            assert "audit_markdown" in data

    def test_api_emretts_parse_raw_text(self, client):
        import urllib.request
        url = f"{client}/api/emretts/parse"
        payload = json.dumps({
            "text": "21- This is a test statement.\n**This is response.**\n*Question?*",
            "engine": "piper"
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})

        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["success"] is True
            assert data["items_count"] == 1
            assert data["stats"]["voices"]["2"] == "en_US-lessac-medium"

    def test_api_emretts_synthesize_empty_fails(self, client):
        import urllib.request
        import urllib.error
        url = f"{client}/api/emretts/synthesize"
        payload = json.dumps({"ssml": ""}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})

        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 400
