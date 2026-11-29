"""Unit and Integration Tests for SSML Conversion, Tag Parsing, and Audio Synthesis.
"""

import os
import re
import json
import zipfile
import tempfile
import urllib.request
import pytest
from http.server import HTTPServer
import threading

from tts_engine.ssml_processor import (
    SSMLProcessor,
    raw_questions_to_ssml,
    parse_ssml_for_synthesis,
    format_break_tags,
    parse_time_to_ms,
    parse_prosody_rate,
    escape_xml_text
)
from tts_engine.base import SynthesisConfig
from web_server import TTSStudioRequestHandler


SAMPLE_10_QUESTIONS = """1. Look at this coat. Do you like it? Yes, I do. How much is it? It is seventy dollars. What is the price of the coat?

2. The sergeant is going outside the building. What must he do?

3. Samuel is going to a party. What can he wear?

4. It is cold. What is Karl doing?

5. Can dogs fly? No, but they can run. What can fish do?

6. It is a very hot and sunny day. Jeff is going swimming. What season is it?

7. What are these on the desk?

8. My family will go to London in October. When will they go there?

9. Tomorrow is Thursday. Yesterday was Tuesday. What is today?

10. This month is May. What is the next month?"""


def test_format_break_tags():
    assert format_break_tags(0) == ""
    assert format_break_tags(1) == '<break time="1s"/>'
    assert format_break_tags(5) == '<break time="5s"/>'
    assert format_break_tags(10) == '<break time="10s"/>'
    assert format_break_tags(15) == '<break time="10s"/><break time="5s"/>'
    assert format_break_tags(20) == '<break time="10s"/><break time="10s"/>'
    assert format_break_tags(25) == '<break time="10s"/><break time="10s"/><break time="5s"/>'
    assert format_break_tags(30) == '<break time="10s"/><break time="10s"/><break time="10s"/>'


def test_parse_prosody_rate():
    assert parse_prosody_rate("0.95") == 0.95
    assert parse_prosody_rate("95%") == 0.95
    assert parse_prosody_rate("-5%") == 0.95
    assert parse_prosody_rate("-10%") == 0.90
    assert parse_prosody_rate("+10%") == 1.10
    assert parse_prosody_rate("slow") == 0.80
    assert parse_prosody_rate("") == 0.95


def test_parse_time_to_ms():
    assert parse_time_to_ms("1s") == 1000
    assert parse_time_to_ms("10s") == 10000
    assert parse_time_to_ms("500ms") == 500
    assert parse_time_to_ms("1.5s") == 1500


def test_escape_xml_text():
    assert escape_xml_text("Tom & Jerry") == "Tom &amp; Jerry"
    assert escape_xml_text("Score < 5 and > 2") == "Score &lt; 5 and &gt; 2"
    # Should not double-escape existing entities
    assert escape_xml_text("Already &amp; &lt; &gt;") == "Already &amp; &lt; &gt;"


def test_raw_questions_to_ssml_exact_10_questions():
    ssml = raw_questions_to_ssml(
        SAMPLE_10_QUESTIONS,
        prosody_rate="0.95",
        intro_break="1s",
        answer_break_sec=20
    )

    assert '<speak>' in ssml
    assert '<prosody rate="0.95">' in ssml
    assert '</prosody>' in ssml
    assert '</speak>' in ssml

    # Verify each question has intro break and double 10s breaks
    for i in range(1, 11):
        assert f'{i}. <break time="1s"/>' in ssml
        assert '<break time="10s"/><break time="10s"/>' in ssml

    # Verify parsing back
    rate, parsed = parse_ssml_for_synthesis(ssml)
    assert rate == 0.95
    assert len(parsed) == 10
    assert parsed[0]["index"] == 1
    assert "Look at this coat" in parsed[0]["clean_text"]
    assert parsed[0]["total_silence_ms"] == 21000  # 1s intro + 20s answer


def test_xml_declaration_and_comments_handling():
    text = """<?xml version="1.0" encoding="utf-8"?>
<!-- Sample SSML Listening Exam -->
<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis">
  <prosody rate="0.95">
1. <break time="1s"/> Look at this coat. <break time="10s"/><break time="10s"/>
  </prosody>
</speak>"""
    rate, parsed = parse_ssml_for_synthesis(text)
    assert len(parsed) == 1
    assert parsed[0]["index"] == 1
    assert "Look at this coat" in parsed[0]["clean_text"]
    assert "<?xml" not in parsed[0]["clean_text"]
    assert "<!--" not in parsed[0]["clean_text"]


def test_xml_special_characters_escaping_and_unescaping():
    raw = "1. Look at Tom & Jerry. Are they < 5 years old? Is 10 > 5?\n2. What's this \"special\" 'quote'?"
    ssml = raw_questions_to_ssml(raw)
    assert "&amp;" in ssml
    assert "&lt;" in ssml
    assert "&gt;" in ssml
    assert "Tom & Jerry" not in ssml

    rate, parsed = parse_ssml_for_synthesis(ssml)
    assert len(parsed) == 2
    # Spoken/cleaned text must have entities decoded back
    assert "&amp;" not in parsed[0]["clean_text"]
    assert "Tom & Jerry" in parsed[0]["clean_text"]
    assert "< 5" in parsed[0]["clean_text"]
    assert "10 > 5" in parsed[0]["clean_text"]


def test_multiline_question_in_ssml():
    text = """<speak>
  <prosody rate="0.95">
1. <break time="1s"/>
Look at this coat.
Do you like it?
<break time="10s"/><break time="10s"/>

2. <break time="1s"/>
The sergeant is going outside.
<break time="10s"/><break time="10s"/>
  </prosody>
</speak>"""
    rate, parsed = parse_ssml_for_synthesis(text)
    assert len(parsed) == 2
    assert parsed[0]["index"] == 1
    assert "Look at this coat" in parsed[0]["clean_text"]
    assert "Do you like it" in parsed[0]["clean_text"]
    assert parsed[0]["total_silence_ms"] == 21000
    assert parsed[1]["index"] == 2


def test_sub_and_emphasis_tags():
    text = """<speak>
  <prosody rate="0.95">
1. <break time="1s"/> Contact <sub alias="Air Traffic Control">ATC</sub> and <emphasis level="strong">confirm</emphasis> altitude. <break time="10s"/>
  </prosody>
</speak>"""
    rate, parsed = parse_ssml_for_synthesis(text)
    assert len(parsed) == 1
    assert "Air Traffic Control" in parsed[0]["clean_text"]
    assert "<sub" not in parsed[0]["clean_text"]
    assert "<emphasis" not in parsed[0]["clean_text"]
    assert "confirm altitude" in parsed[0]["clean_text"]


def test_ssml_conversion_edge_cases():
    # Empty input
    empty_ssml = raw_questions_to_ssml("")
    assert '<speak>' in empty_ssml

    # Unnumbered lines
    raw_lines = "First question text.\nSecond question text."
    ssml = raw_questions_to_ssml(raw_lines, intro_break="500ms", answer_break_sec=10)
    rate, parsed = parse_ssml_for_synthesis(ssml)
    assert len(parsed) == 2
    assert parsed[0]["index"] == 1
    assert parsed[1]["index"] == 2
    assert parsed[0]["total_silence_ms"] == 10500  # 500ms + 10000ms

    # Parenthesis numbers e.g. "1) ... 2) ..."
    paren_text = "1) Hello there?\n2) How are you?"
    ssml_paren = raw_questions_to_ssml(paren_text)
    rate, parsed = parse_ssml_for_synthesis(ssml_paren)
    assert len(parsed) == 2
    assert parsed[0]["index"] == 1

    # Zero intro break
    ssml_zero = raw_questions_to_ssml("1. Hello", intro_break="0s", answer_break_sec=5)
    assert '<break time="0s"/>' not in ssml_zero
    assert '<break time="5s"/>' in ssml_zero


def test_synthesize_ssml_offline_and_clean_filenames(tmp_path):
    proc = SSMLProcessor()
    test_ssml = """<speak>
  <prosody rate="0.95">
1. <break time="500ms"/> Is this a coat? <break time="1s"/><break time="1s"/>
2. <break time="500ms"/> Yes it is. <break time="1s"/>
  </prosody>
</speak>"""

    out_dir = str(tmp_path / "ssml_test_out")
    config = SynthesisConfig(engine_name="offline", audio_format="mp3")
    res = proc.synthesize_ssml(test_ssml, out_dir, config=config, create_master=True, create_zip=True)

    assert res["success"] is True
    assert res["total_questions"] == 2
    assert res["total_duration_ms"] > 3000
    assert os.path.exists(res["master_path"])
    assert os.path.exists(res["zip_path"])
    assert os.path.exists(os.path.join(out_dir, "exam.ssml"))
    assert os.path.exists(os.path.join(out_dir, "manifest.json"))

    # Verify filenames do not duplicate the question index (e.g. q01_is_this_a_coat.mp3, not q01_1_...)
    assert res["questions"][0]["filename"].startswith("q01_is_this_a_coat")
    assert not res["questions"][0]["filename"].startswith("q01_1_")

    # Verify ZIP contents
    with zipfile.ZipFile(res["zip_path"], 'r') as zf:
        namelist = zf.namelist()
        assert "listening_exam_master.mp3" in namelist
        assert "exam.ssml" in namelist
        assert "manifest.json" in namelist
        assert any(n.startswith("q01_is_this_a_coat") for n in namelist)
        assert any(n.startswith("q02_yes_it_is") for n in namelist)


@pytest.fixture(scope="module")
def local_server():
    server = HTTPServer(("127.0.0.1", 0), TTSStudioRequestHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_api_ssml_convert_endpoint(local_server):
    url = f"{local_server}/api/ssml/convert"
    payload = json.dumps({
        "text": SAMPLE_10_QUESTIONS,
        "rate": "0.95",
        "intro_break": "1s",
        "answer_break_seconds": 20
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("success") is True
        assert data.get("total_questions") == 10
        assert '<prosody rate="0.95">' in data.get("ssml")
        assert len(data.get("questions")) == 10


def test_api_ssml_synthesize_endpoint(local_server):
    url = f"{local_server}/api/ssml/synthesize"
    test_ssml = """<speak>
  <prosody rate="0.95">
1. <break time="300ms"/> Cold weather. <break time="500ms"/>
  </prosody>
</speak>"""
    payload = json.dumps({
        "ssml": test_ssml,
        "engine": "offline"
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("success") is True
        assert data.get("total_questions") == 1
        assert "master_url" in data
        assert "zip_url" in data
        assert len(data.get("questions")) == 1


def test_parse_multivoice_markup_exact_prompt_example():
    """Verify parsing user's exact example:
    he is young **she is beautiful** *they are old*
    we are still here
    """
    from tts_engine.ssml_processor import parse_multivoice_markup

    raw_text = """he is young **she is beautiful** *they are old*
we are still here"""

    questions = parse_multivoice_markup(raw_text)
    assert len(questions) == 2

    # Question 1: 3 voices (Guy, Jenny, Ryan)
    q1 = questions[0]
    assert q1["index"] == 1
    assert len(q1["segments"]) == 3
    assert q1["segments"][0]["voice_id"] == 1
    assert q1["segments"][0]["text"] == "he is young"
    assert q1["segments"][1]["voice_id"] == 2
    assert q1["segments"][1]["text"] == "she is beautiful"
    assert q1["segments"][2]["voice_id"] == 3
    assert q1["segments"][2]["text"] == "they are old"

    # Question 2: Voice 1 (Guy) because voice order reset to Voice 1
    q2 = questions[1]
    assert q2["index"] == 2
    assert len(q2["segments"]) == 1
    assert q2["segments"][0]["voice_id"] == 1
    assert q2["segments"][0]["text"] == "we are still here"


def test_raw_questions_to_ssml_multivoice_exact_xml():
    """Verify multi-voice SSML output structure matches task specification."""
    raw_text = """he is young **she is beautiful** *they are old*
we are still here"""

    ssml = raw_questions_to_ssml(
        raw_text,
        prosody_rate="0.95",
        intro_break="1s",
        answer_break_sec=20.0,
        inter_voice_break="1s",
        voice1="en-US-GuyNeural",
        voice2="en-US-JennyNeural",
        voice3="en-GB-RyanNeural"
    )

    # Validate structure
    assert '<speak>' in ssml
    assert '</speak>' in ssml
    assert '<!-- Soru 1 -->' in ssml
    assert '<!-- Soru 2 -->' in ssml

    # Soru 1 voice blocks
    assert '<voice name="en-US-GuyNeural">' in ssml
    assert '<voice name="en-US-JennyNeural">' in ssml
    assert '<voice name="en-GB-RyanNeural">' in ssml

    assert '1. <break time="1s"/> he is young <break time="1s"/>' in ssml
    assert 'she is beautiful <break time="1s"/>' in ssml
    assert 'they are old <break time="10s"/><break time="10s"/>' in ssml

    # Soru 2 voice blocks
    assert '2. <break time="1s"/> we are still here <break time="10s"/><break time="10s"/>' in ssml

    # Parse back and verify
    rate, parsed = parse_ssml_for_synthesis(ssml)
    assert rate == 0.95
    assert len(parsed) == 2
    assert parsed[0]["index"] == 1
    assert "he is young" in parsed[0]["clean_text"]
    assert "she is beautiful" in parsed[0]["clean_text"]
    assert "they are old" in parsed[0]["clean_text"]
    # Total silence for Q1: 1s intro + 1s inter + 1s inter + 20s answer = 23s
    assert parsed[0]["total_silence_ms"] == 23000

    assert parsed[1]["index"] == 2
    assert "we are still here" in parsed[1]["clean_text"]
    # Total silence for Q2: 1s intro + 20s answer = 21s
    assert parsed[1]["total_silence_ms"] == 21000


def test_multivoice_html_and_markdown_variants():
    """Verify HTML tags (<b>, <i>, <strong>, <em>) and underscore markdown variants."""
    from tts_engine.ssml_processor import parse_multivoice_markup

    raw = "Normal text <b>bold html</b> <i>italic html</i>\nNext line <strong>strong</strong> _emphasis_"
    qs = parse_multivoice_markup(raw)
    assert len(qs) == 2

    # Soru 1
    assert qs[0]["segments"][0]["voice_id"] == 1
    assert qs[0]["segments"][1]["voice_id"] == 2
    assert qs[0]["segments"][1]["text"] == "bold html"
    assert qs[0]["segments"][2]["voice_id"] == 3
    assert qs[0]["segments"][2]["text"] == "italic html"

    # Soru 2
    assert qs[1]["segments"][0]["voice_id"] == 1
    assert qs[1]["segments"][1]["voice_id"] == 2
    assert qs[1]["segments"][1]["text"] == "strong"
    assert qs[1]["segments"][2]["voice_id"] == 3
    assert qs[1]["segments"][2]["text"] == "emphasis"


def test_synthesize_ssml_multivoice_offline(tmp_path):
    """Verify end-to-end synthesis of multi-voice SSML in offline mode."""
    proc = SSMLProcessor()
    raw_text = "he is young **she is beautiful** *they are old*\nwe are still here"
    ssml = proc.convert_to_ssml(
        raw_text,
        prosody_rate="0.95",
        intro_break="500ms",
        answer_break_sec=2.0,
        inter_voice_break="500ms"
    )

    out_dir = str(tmp_path / "mv_test_out")
    cfg = SynthesisConfig(engine_name="offline", audio_format="mp3")
    res = proc.synthesize_ssml(ssml, out_dir, config=cfg, create_master=True, create_zip=True)

    assert res["success"] is True
    assert res["total_questions"] == 2
    assert os.path.exists(res["master_path"])
    assert os.path.exists(res["zip_path"])

    # Questions filenames
    assert res["questions"][0]["filename"].startswith("q01_")
    assert res["questions"][1]["filename"].startswith("q02_")


def test_api_ssml_convert_multivoice_endpoint(local_server):
    """Verify /api/ssml/convert with multi-voice text and custom voice settings."""
    url = f"{local_server}/api/ssml/convert"
    payload = json.dumps({
        "text": "he is young **she is beautiful** *they are old*\nwe are still here",
        "rate": "0.95",
        "intro_break": "1s",
        "answer_break_seconds": 20,
        "inter_voice_break": "1s",
        "voice1": "en-US-GuyNeural",
        "voice2": "en-US-JennyNeural",
        "voice3": "en-GB-RyanNeural"
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data.get("success") is True
        assert data.get("total_questions") == 2
        assert '<voice name="en-US-GuyNeural">' in data.get("ssml")
        assert '<voice name="en-US-JennyNeural">' in data.get("ssml")
        assert '<voice name="en-GB-RyanNeural">' in data.get("ssml")
        assert len(data.get("questions")) == 2
        assert len(data.get("questions")[0]["voice_segments"]) == 3
        # Verify voice_id is explicitly provided in voice_segments
        assert data["questions"][0]["voice_segments"][0]["voice_id"] == 1
        assert data["questions"][0]["voice_segments"][1]["voice_id"] == 2
        assert data["questions"][0]["voice_segments"][2]["voice_id"] == 3


def test_multivoice_punctuation_and_double_underscore_robustness():
    """Verify that periods/commas outside markup attach properly and double underscores strip cleanly."""
    from tts_engine.ssml_processor import parse_multivoice_markup, parse_prosody_rate

    # 1. Trailing punctuation outside formatting
    raw_punct = "he is young. **she is beautiful**. *they are old*.\nwe are still here."
    qs = parse_multivoice_markup(raw_punct)
    assert len(qs) == 2, f"Expected 2 questions, got {len(qs)}"
    assert qs[0]["segments"][0]["text"] == "he is young."
    assert qs[0]["segments"][1]["text"] == "she is beautiful."
    assert qs[0]["segments"][2]["text"] == "they are old."
    assert qs[1]["segments"][0]["text"] == "we are still here."

    # 2. Double underscore clean stripping (no trailing underscore left)
    raw_u = "Normal __bold underscore__ _italic underscore_"
    qs_u = parse_multivoice_markup(raw_u)
    assert len(qs_u) == 1
    assert qs_u[0]["segments"][1]["text"] == "bold underscore"
    assert not qs_u[0]["segments"][1]["text"].endswith("_")

    # 3. Question starting directly with bold or italic
    raw_bold_start = "1. **she is beautiful** *they are old*\n2. **we are still here**"
    qs_b = parse_multivoice_markup(raw_bold_start)
    assert len(qs_b) == 2
    assert qs_b[0]["segments"][0]["voice_id"] == 2
    assert qs_b[0]["segments"][0]["text"] == "she is beautiful"
    # Ensure no empty Voice 1 prefix segment was added
    assert not any(s["text"] == "" for s in qs_b[0]["segments"])

    # 4. Turkish decimal comma rate parsing
    assert parse_prosody_rate("0,95") == 0.95
    assert parse_prosody_rate("0,80") == 0.80
    assert parse_prosody_rate("1,25") == 1.25


def test_synthesize_ssml_multivoice_edge_network(tmp_path):
    """Deep verification: live multi-voice synthesis with Edge TTS actors."""
    proc = SSMLProcessor()
    raw_text = "he is young **she is beautiful** *they are old*\nwe are still here"
    ssml = proc.convert_to_ssml(
        raw_text,
        prosody_rate="0.95",
        intro_break="300ms",
        answer_break_sec=1.0,
        inter_voice_break="300ms"
    )

    out_dir = str(tmp_path / "edge_mv_test_out")
    cfg = SynthesisConfig(engine_name="edge", audio_format="mp3")
    res = proc.synthesize_ssml(ssml, out_dir, config=cfg, create_master=True, create_zip=True)

    assert res["success"] is True
    assert res["total_questions"] == 2
    assert os.path.exists(res["master_path"])
    assert os.path.exists(res["zip_path"])
    assert os.path.getsize(res["master_path"]) > 1000
    assert res["questions"][0]["filename"].startswith("q01_")
    assert res["questions"][1]["filename"].startswith("q02_")


def test_template_1_8_21_parsing():
    """Verify Template 1 (8-21) SSML parses exactly 25 exam questions with Ken & Natalie actors."""
    template_path = os.path.join(os.path.dirname(__file__), "..", "presets", "template_1_8_21.ssml")
    with open(template_path, "r", encoding="utf-8") as f:
        ssml = f.read()

    rate, questions = parse_ssml_for_synthesis(ssml)
    assert rate == 0.75

    exam_qs = [q for q in questions if not q.get("is_intro") and not q.get("is_outro")]
    assert len(exam_qs) == 25

    # Question 1: Maria
    q1 = exam_qs[0]
    assert q1["index"] == 1
    assert "Has Maria been busy" in q1["clean_text"]

    # Question 24: How many miles
    q24 = exam_qs[23]
    assert q24["index"] == 24
    assert "How many miles has this car been driven" in q24["clean_text"]

    # Question 25: Officer Davis paragraph and directions
    q25 = exam_qs[24]
    assert q25["index"] == 25
    assert "Officer Davis works at the Southern border" in q25["clean_text"]
    assert "Directions for item 25" in q25["clean_text"]

    # Intro & Outro
    intros = [q for q in questions if q.get("is_intro")]
    outros = [q for q in questions if q.get("is_outro")]
    assert len(intros) == 1
    assert "Directions for items 1 to 24" in intros[0]["clean_text"]
    assert len(outros) == 1
    assert "end of the listening part" in outros[0]["clean_text"]


def test_all_six_templates_parse_correctly():
    """Verify all 6 SSML templates parse cleanly with positive question counts."""
    import glob
    presets_dir = os.path.join(os.path.dirname(__file__), "..", "presets")
    template_files = sorted(glob.glob(os.path.join(presets_dir, "template_*.ssml")))
    assert len(template_files) == 6

    expected_counts = {
        "template_1_8_21.ssml": 25,
        "template_2_ecl_25_dialogue.ssml": 25,
        "template_3_quiz_15.ssml": 15,
        "template_4_standard_10.ssml": 10,
        "template_5_paragraph_5.ssml": 5,
        "template_6_custom_empty.ssml": 25
    }

    for t_file in template_files:
        fname = os.path.basename(t_file)
        with open(t_file, "r", encoding="utf-8") as f:
            ssml = f.read()
        rate, questions = parse_ssml_for_synthesis(ssml)
        exam_qs = [q for q in questions if not q.get("is_intro") and not q.get("is_outro")]
        expected = expected_counts.get(fname)
        assert len(exam_qs) == expected, f"{fname} expected {expected} questions, got {len(exam_qs)}"


def test_synthesize_template_1_offline(tmp_path):
    """Verify offline synthesis of Template 1 (8-21) produces question MP3s and ZIP package."""
    proc = SSMLProcessor()
    template_path = os.path.join(os.path.dirname(__file__), "..", "presets", "template_1_8_21.ssml")
    with open(template_path, "r", encoding="utf-8") as f:
        ssml = f.read()

    # Create short slice for fast test execution: intro + 2 questions + outro
    short_ssml = """<speak>
  <!-- Blok 1: Yönergeler -->
  <voice name="en-US-GuyNeural">
    <prosody rate="0.75">
      Part 1 Listening. Directions for items 1 to 24. <break time="1s"/>
    </prosody>
  </voice>
  <!-- Blok 2: Sorular -->
  <voice name="en-US-GuyNeural">
    <prosody rate="0.75">
      1. <break time="200ms"/> Has Maria been busy? <break time="500ms"/>
      2. <break time="200ms"/> Did Tony create that recipe? <break time="500ms"/>
    </prosody>
  </voice>
  <!-- Blok 5: Kapanış -->
  <voice name="en-US-GuyNeural">
    <prosody rate="0.75">
      This is the end of the listening part. <break time="500ms"/>
    </prosody>
  </voice>
</speak>"""

    out_dir = str(tmp_path / "t1_test_out")
    cfg = SynthesisConfig(engine_name="offline", audio_format="mp3")
    res = proc.synthesize_ssml(short_ssml, out_dir, config=cfg, create_master=True, create_zip=True)

    assert res["success"] is True
    assert res["total_questions"] == 2
    assert os.path.exists(res["master_path"])
    assert os.path.exists(res["zip_path"])
    assert os.path.exists(os.path.join(out_dir, "exam.ssml"))
    assert os.path.exists(os.path.join(out_dir, "manifest.json"))

    # Verify ZIP contains all items
    with zipfile.ZipFile(res["zip_path"], "r") as zf:
        namelist = zf.namelist()
        assert "listening_exam_master.mp3" in namelist
        assert "exam.ssml" in namelist
        assert "manifest.json" in namelist
        assert any(n.startswith("q01_") for n in namelist)
        assert any(n.startswith("q02_") for n in namelist)


def test_template_5_outro_properly_extracted():
    """Verify Template 5 extracts 5 exam questions and correctly separates the closing statement as an outro."""
    presets_dir = os.path.join(os.path.dirname(__file__), "..", "presets")
    t5_path = os.path.join(presets_dir, "template_5_paragraph_5.ssml")
    with open(t5_path, "r", encoding="utf-8") as f:
        ssml = f.read()

    rate, questions = parse_ssml_for_synthesis(ssml)
    exam_qs = [q for q in questions if not q.get("is_intro") and not q.get("is_outro")]
    intro_qs = [q for q in questions if q.get("is_intro")]
    outro_qs = [q for q in questions if q.get("is_outro")]

    assert len(exam_qs) == 5, f"Expected 5 exam questions, got {len(exam_qs)}"
    assert len(intro_qs) == 1, f"Expected 1 intro, got {len(intro_qs)}"
    assert len(outro_qs) == 1, f"Expected 1 outro, got {len(outro_qs)}"

    # Ensure Question 5 does NOT contain the closing statement
    q5 = [q for q in exam_qs if q["index"] == 5][0]
    assert "concludes" not in q5["clean_text"].lower()

    # Ensure outro contains the closing statement
    assert "concludes" in outro_qs[0]["clean_text"].lower()


def test_question_24_no_collision_with_intro_directions():
    """Verify Question 24 does not match or corrupt 'Directions for items 1 to 24.' in the intro block."""
    presets_dir = os.path.join(os.path.dirname(__file__), "..", "presets")
    t1_path = os.path.join(presets_dir, "template_1_8_21.ssml")
    with open(t1_path, "r", encoding="utf-8") as f:
        ssml = f.read()

    # Pattern with line/newline anchor
    line_re = re.compile(r'((?:^|\n)\s*24\.\s*<break[^>]*\/?>\s*)([\s\S]*?)(\s*<break\s+time=)', re.IGNORECASE)
    match = line_re.search(ssml)
    assert match is not None
    # Group 2 should be question 24's actual text
    assert "miles has this car been driven" in match.group(2)
    assert "Directions for items 1 to 24" not in match.group(2)

