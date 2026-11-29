"""Listening Exam AI Agent Engine (Emre-TTS Agent v2).
Parses Word (.docx) and Markdown/Text exam documents based on typography formatting:
- Normal text = Voice 1 (Guy / Piper Ryan)
- Bold text = Voice 2 (Jenny / Piper Lessac)
- Italic text = Voice 3 (Ryan / Piper Turkish)

Applies exact pause rules, normalization, generates format audit tables (_denetim.md),
and synthesizes listening exams with individual question MP3s, master MP3, and ZIP archive.
"""

import os
import re
import io
import json
from xml.sax.saxutils import escape
from typing import List, Dict, Any, Tuple, Optional, Union

try:
    import docx
    from docx import Document
except ImportError:
    docx = None
    Document = None

VOICE_MAPS = {
    "edge": {
        1: "en-US-GuyNeural",
        2: "en-US-JennyNeural",
        3: "en-GB-RyanNeural"
    },
    "piper": {
        1: "en_US-ryan-medium",
        2: "en_US-lessac-medium",
        3: "tr_TR-dfki-medium"
    },
    "offline": {
        1: "offline",
        2: "offline",
        3: "offline"
    }
}

DEFAULT_RATE = "0.75"

STRUCT_REGEX = re.compile(
    r"^(american language course|books?\s|part\s*\d|directions for|listen to|this is the end|[A-Z]{2,4}[- ]?[IVN0-9]+\s*[-–—]\s*part)",
    re.I
)
NUM_REGEX = re.compile(
    r"^\s*(?:(?:Question|Soru|Item|Q|Madde)\s*)?\(?(\d+)\)?\s*[\.\)\-–—:]\s*",
    re.I
)
PUNCT_ONLY_REGEX = re.compile(r"^[\s\.,;:!?\-–—'\"“”‘’()]*$")
MD_SPLIT_REGEX = re.compile(r"(\*\*\*.*?\*\*\*|\*\*.*?\*\*|\*.*?\*|<b>.*?<\/b>|<i>.*?<\/i>)", re.DOTALL)
SENTENCE_END_REGEX = re.compile(r'[\.\?!:;]["\'”’]?\s*$')
LEGACY_LABEL_REGEX = re.compile(r'\b(Man|Woman|Narrator|Kadın|Erkek|Anlatıcı|\(Farklı ses\))\s*:', re.I)


def escape_xml(text: str) -> str:
    """Escape &, <, > characters avoiding double escaping of existing XML entities."""
    if not text:
        return ""
    escaped = re.sub(r'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', '&amp;', text)
    escaped = escaped.replace('<', '&lt;').replace('>', '&gt;')
    return escaped


def normalize_exam_text(text: str) -> str:
    """Normalize text according to AGENT_GOREV_LISTESI_v2.md §3."""
    if not text:
        return ""
    # Sgt. -> Sergeant
    t = re.sub(r'\bSgt\.?', 'Sergeant', text)
    # Clock times: 9.00 -> 9, 5.00 -> 5
    t = re.sub(r'\b(\d+)\.00\b', r'\1', t)
    return t


def br(time_str: str) -> str:
    """Generate SSML break tag."""
    return f'<break time="{time_str}"/>'


WAIT_QUESTION_END = br("5s") * 3  # 15s pause at question end


def _chain_style_attr(style, attr: str):
    """Walk up base styles to find inherited font attribute."""
    while style is not None:
        if hasattr(style, 'font') and style.font is not None:
            v = getattr(style.font, attr, None)
            if v is not None:
                return v
        style = getattr(style, 'base_style', None)
    return False


def resolve_docx_attr(run, para, attr: str) -> bool:
    """Resolve bold/italic taking run, run.style, and para.style inheritance into account."""
    v = getattr(run, attr, None)
    if v is not None:
        return bool(v)
    if getattr(run, 'style', None) is not None:
        v_style = _chain_style_attr(run.style, attr)
        if v_style:
            return True
    return bool(_chain_style_attr(getattr(para, 'style', None), attr))


def is_structural_para(para) -> bool:
    """Check if paragraph is a title, heading, directions or closing statement."""
    style = getattr(para, 'style', None)
    while style is not None:
        name = (getattr(style, 'name', '') or "").lower()
        if name.startswith(("heading", "title")):
            return True
        style = getattr(style, 'base_style', None)
    return bool(STRUCT_REGEX.match(para.text.strip()))


def is_structural_text(txt: str) -> bool:
    """Check if plain text string is structural."""
    clean = txt.strip()
    return bool(STRUCT_REGEX.match(clean))


def iter_doc_paragraphs(doc):
    """Iterate over all paragraphs in body and inside tables in document order."""
    if hasattr(doc, 'iter_inner_content') and docx is not None:
        for block in doc.iter_inner_content():
            if isinstance(block, getattr(docx.text.paragraph, 'Paragraph', object)):
                yield block
            elif hasattr(block, 'rows'):  # Table
                for row in block.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield p
    else:
        for p in doc.paragraphs:
            yield p
        for tbl in getattr(doc, 'tables', []):
            for row in tbl.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        yield p


def check_intra_sentence_splits(segments: List[Tuple[int, str, str]], flags: List[str]):
    """Detect mid-sentence formatting transitions according to AGENT_GOREV_LISTESI_v2.md §0.3 & §7."""
    for idx in range(len(segments) - 1):
        v1, t1, _ = segments[idx]
        v2, t2, _ = segments[idx + 1]
        if v1 != v2 and t1.strip() and t2.strip():
            if not SENTENCE_END_REGEX.search(t1.strip()):
                prev_words = t1.strip().split()[-3:]
                next_words = t2.strip().split()[:3]
                flags.append(
                    f"ORTASI BÖLÜNMÜŞ CÜMLE: '...{' '.join(prev_words)}' -> '{' '.join(next_words)}...' "
                    f"(Ses {v1} -> Ses {v2}), ONAY GEREKLİ"
                )


def check_legacy_labels(texts: List[str], had_formatting: bool, flags: List[str]):
    """Detect legacy Man:/Woman:/Narrator: labels when no formatting is present (§0.9)."""
    if not had_formatting:
        combined = " ".join(texts)
        matches = list(LEGACY_LABEL_REGEX.finditer(combined))
        if matches:
            labels_found = sorted(list({m.group(1) for m in matches}))
            flags.append(
                f"ESKİ KALIP TESPİT EDİLDİ: Belgede kalın/italik biçimlendirme bulunamadı ancak "
                f"{labels_found} etiketleri mevcut. Etiket kalıbına mı geçilsin? (ONAY GEREKLİ)"
            )


def extract_docx_segments(para, flags: List[str]) -> List[Tuple[int, str, str]]:
    """Split paragraph runs into (voice_id, text, format_label) segments.
    Applies punctuation run inheritance rule (§0.2).
    """
    raw_runs = []
    for r in para.runs:
        if not r.text:
            continue
        b = resolve_docx_attr(r, para, "bold")
        i = resolve_docx_attr(r, para, "italic")

        fmt = "Normal"
        if b and i:
            flags.append(f"BOLD+ITALIC: '{r.text.strip()}' -> Ses 3 varsayıldı, ONAY GEREKLİ")
            v = 3
            fmt = "Kalın+İtalik"
        elif i:
            v = 3
            fmt = "İtalik"
        elif b:
            v = 2
            fmt = "Kalın"
        else:
            v = 1
            fmt = "Normal"

        if PUNCT_ONLY_REGEX.match(r.text) and raw_runs:
            # Inherit previous run's voice and format
            v = raw_runs[-1][0]
            fmt = raw_runs[-1][2]

        raw_runs.append([v, r.text, fmt])

    # If first runs were punctuation-only, inherit from first non-punct run
    first_non_punct = next((item for item in raw_runs if not PUNCT_ONLY_REGEX.match(item[1])), None)
    if first_non_punct:
        for item in raw_runs:
            if PUNCT_ONLY_REGEX.match(item[1]):
                item[0] = first_non_punct[0]
                item[2] = first_non_punct[2]
            else:
                break

    # Merge adjacent same-voice runs
    merged = []
    for v, t, fmt in raw_runs:
        if merged and merged[-1][0] == v:
            merged[-1][1] += t
        else:
            merged.append([v, t, fmt])

    return [(v, t, fmt) for v, t, fmt in merged]


def extract_markdown_segments(text: str, flags: List[str]) -> List[Tuple[int, str, str]]:
    """Parse Markdown formatting (bold **, italic *) into voice segments."""
    tokens = MD_SPLIT_REGEX.split(text)
    raw = []
    for token in tokens:
        if not token:
            continue
        token_strip = token.strip()
        if (token_strip.startswith("***") and token_strip.endswith("***")) or \
           (token_strip.startswith("<b><i>") and token_strip.endswith("</i></b>")):
            inner = token_strip.strip("*").replace("<b><i>", "").replace("</i></b>", "")
            flags.append(f"BOLD+ITALIC: '{inner}' -> Ses 3 varsayıldı, ONAY GEREKLİ")
            raw.append([3, inner, "Kalın+İtalik"])
        elif (token_strip.startswith("**") and token_strip.endswith("**")) or \
             (token_strip.startswith("<b>") and token_strip.endswith("</b>")):
            inner = token_strip[2:-2] if token_strip.startswith("**") else token_strip[3:-4]
            raw.append([2, inner, "Kalın"])
        elif (token_strip.startswith("*") and token_strip.endswith("*")) or \
             (token_strip.startswith("<i>") and token_strip.endswith("</i>")):
            inner = token_strip[1:-1] if token_strip.startswith("*") else token_strip[3:-4]
            raw.append([3, inner, "İtalik"])
        else:
            v = 1
            fmt = "Normal"
            if PUNCT_ONLY_REGEX.match(token) and raw:
                v = raw[-1][0]
                fmt = raw[-1][2]
            raw.append([v, token, fmt])

    # If first runs were punctuation-only, inherit from first non-punct run
    first_non_punct = next((item for item in raw if not PUNCT_ONLY_REGEX.match(item[1])), None)
    if first_non_punct:
        for item in raw:
            if PUNCT_ONLY_REGEX.match(item[1]):
                item[0] = first_non_punct[0]
                item[2] = first_non_punct[2]
            else:
                break

    merged = []
    for v, t, fmt in raw:
        if merged and merged[-1][0] == v:
            merged[-1][1] += t
        else:
            merged.append([v, t, fmt])
    return [(v, t, fmt) for v, t, fmt in merged]


class EmreTTSAgent:
    """Agent implementing AGENT_GOREV_LISTESI_v2.md listening exam parsing & synthesis."""

    def __init__(self, engine: str = "edge", rate: str = DEFAULT_RATE, custom_voices: Optional[Dict[int, str]] = None):
        self.engine = engine.lower()
        self.rate = rate
        base_map = VOICE_MAPS.get(self.engine, VOICE_MAPS["edge"]).copy()
        if custom_voices:
            base_map.update(custom_voices)
        self.voices = base_map

    def parse_docx(self, docx_source: Union[str, bytes, io.BytesIO]) -> Dict[str, Any]:
        """Parse Word (.docx) document into SSML and Format Audit Data."""
        if Document is None:
            raise ImportError("python-docx is not installed. Run 'pip install python-docx'.")

        if isinstance(docx_source, bytes):
            docx_file = io.BytesIO(docx_source)
        elif isinstance(docx_source, (str, io.BytesIO)):
            docx_file = docx_source
        else:
            raise TypeError("docx_source must be a file path, bytes, or BytesIO.")

        doc = Document(docx_file)
        flags: List[str] = []
        items: List[Dict[str, Any]] = []
        blocks: List[Tuple[int, Any, str]] = []
        cur_item: Optional[Dict[str, Any]] = None
        auto_q_no = 1

        for p in iter_doc_paragraphs(doc):
            txt = p.text.strip()
            if not txt:
                continue

            # Check structural paragraphs (Directions, Closing, Titles)
            if is_structural_para(p):
                cur_item = None
                normalized_txt = normalize_exam_text(txt)
                is_long_pause = bool(re.match(r"(directions|listen|this is the end)", txt, re.I))
                end_pause = br("5s") if is_long_pause else br("1s")
                blocks.append((1, f"{escape_xml(normalized_txt)} {end_pause}", "STRUCT", txt))
                continue

            num_match = NUM_REGEX.match(p.text)
            segs = extract_docx_segments(p, flags)
            if not segs:
                continue

            if num_match:
                q_no = int(num_match.group(1))
                auto_q_no = q_no + 1
                cur_item = {"no": q_no, "segs": []}
                items.append(cur_item)
                blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))
                # Strip the leading number from the first segment
                first_text = segs[0][1]
                segs[0] = (segs[0][0], NUM_REGEX.sub("", first_text, count=1).lstrip(), segs[0][2])
            else:
                first_v = segs[0][0]
                if cur_item is None:
                    q_no = auto_q_no
                    auto_q_no += 1
                    cur_item = {"no": q_no, "segs": []}
                    items.append(cur_item)
                    blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))
                else:
                    existing_voices = [s[0] for s in cur_item["segs"]]
                    if first_v == 1 and (1 in existing_voices or 2 in existing_voices or 3 in existing_voices):
                        q_no = auto_q_no
                        auto_q_no += 1
                        cur_item = {"no": q_no, "segs": []}
                        items.append(cur_item)
                        blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))

            for v, t, fmt in segs:
                if t.strip():
                    norm_t = normalize_exam_text(t)
                    cur_item["segs"].append((v, norm_t, fmt))

        # Check intra-sentence splits for each item
        for it in items:
            check_intra_sentence_splits(it["segs"], flags)

        # Check legacy speaker labels when no formatting is present (§0.9)
        had_formatting = any(s[0] in (2, 3) for it in items for s in it["segs"])
        all_texts = [s[1] for it in items for s in it["segs"]]
        if not had_formatting and all_texts:
            check_legacy_labels(all_texts, had_formatting, flags)

        return self._build_result(blocks, items, flags)

    def parse_text(self, text: str) -> Dict[str, Any]:
        """Parse raw text or Markdown into SSML and Format Audit Data."""
        flags: List[str] = []
        items: List[Dict[str, Any]] = []
        blocks: List[Tuple[int, Any, str]] = []
        cur_item: Optional[Dict[str, Any]] = None
        auto_q_no = 1

        lines = text.splitlines()

        for line in lines:
            clean = line.strip()
            if not clean:
                # Blank line marks question boundary (§0.8.a)
                cur_item = None
                continue

            if is_structural_text(clean):
                cur_item = None
                normalized_txt = normalize_exam_text(clean)
                is_long_pause = bool(re.match(r"(directions|listen|this is the end)", clean, re.I))
                end_pause = br("5s") if is_long_pause else br("1s")
                blocks.append((1, f"{escape_xml(normalized_txt)} {end_pause}", "STRUCT", clean))
                continue

            num_match = NUM_REGEX.match(clean)
            segs = extract_markdown_segments(clean, flags)
            if not segs:
                continue

            if num_match:
                q_no = int(num_match.group(1))
                auto_q_no = q_no + 1
                cur_item = {"no": q_no, "segs": []}
                items.append(cur_item)
                blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))
                first_text = segs[0][1]
                segs[0] = (segs[0][0], NUM_REGEX.sub("", first_text, count=1).lstrip(), segs[0][2])
            else:
                first_v = segs[0][0]
                if cur_item is None:
                    q_no = auto_q_no
                    auto_q_no += 1
                    cur_item = {"no": q_no, "segs": []}
                    items.append(cur_item)
                    blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))
                else:
                    existing_voices = [s[0] for s in cur_item["segs"]]
                    if first_v == 1 and (1 in existing_voices or 2 in existing_voices or 3 in existing_voices):
                        q_no = auto_q_no
                        auto_q_no += 1
                        cur_item = {"no": q_no, "segs": []}
                        items.append(cur_item)
                        blocks.append((0, cur_item, "ITEM", f"Soru {q_no}"))

            for v, t, fmt in segs:
                if t.strip():
                    norm_t = normalize_exam_text(t)
                    cur_item["segs"].append((v, norm_t, fmt))

        # Check intra-sentence splits for each item
        for it in items:
            check_intra_sentence_splits(it["segs"], flags)

        # Check legacy speaker labels when no formatting is present (§0.9)
        had_formatting = any(s[0] in (2, 3) for it in items for s in it["segs"])
        all_texts = [s[1] for it in items for s in it["segs"]]
        if not had_formatting and all_texts:
            check_legacy_labels(all_texts, had_formatting, flags)

        return self._build_result(blocks, items, flags)

    def _build_result(self, blocks: List[Tuple[int, Any, str]], items: List[Dict[str, Any]], flags: List[str]) -> Dict[str, Any]:
        """Assemble structured SSML, Audit Table, and Summary Statistics."""
        final_ssml_blocks = []
        audit_table: List[Dict[str, Any]] = []
        total_word_count = 0
        total_silence_sec = 0.0

        for block_entry in blocks:
            tag = block_entry[2]
            if tag == "STRUCT":
                v, content, _, orig_text = block_entry
                final_ssml_blocks.append((v, content, f"STRUCT: {orig_text[:30]}", "STRUCT"))
                words = len(orig_text.split())
                total_word_count += words
                pause_s = 5.0 if "5s" in content else 1.0
                total_silence_sec += pause_s
                audit_table.append({
                    "item": "Yapısal",
                    "voice_id": 1,
                    "voice_label": "Ses 1",
                    "voice_name": self.voices.get(1, "en-US-GuyNeural"),
                    "format": "Yapısal / Başlık",
                    "preview": orig_text[:60],
                    "text": orig_text,
                    "warnings": []
                })
            elif tag == "ITEM":
                item_data = block_entry[1]
                q_no = item_data["no"]
                segs = item_data["segs"]
                seg_count = len(segs)

                # Track words and silence
                total_silence_sec += 1.0  # 1s after question number
                if seg_count > 1:
                    total_silence_sec += (seg_count - 1) * 1.0  # 1s between speaker changes
                total_silence_sec += 15.0  # 3 x 5s at question end

                for k, (sv, st, s_fmt) in enumerate(segs):
                    clean_t = st.strip()
                    words = len(clean_t.split())
                    total_word_count += words

                    pre = f'{q_no}. {br("1s")} ' if k == 0 else f'{br("1s")} '
                    post = f" {WAIT_QUESTION_END}" if k == seg_count - 1 else ""
                    escaped_body = escape_xml(clean_t)
                    ssml_text = f"{pre}{escaped_body}{post}"

                    final_ssml_blocks.append((sv, ssml_text, f"madde {q_no}", f"Soru {q_no}"))

                    audit_table.append({
                        "item": q_no,
                        "voice_id": sv,
                        "voice_label": f"Ses {sv}",
                        "voice_name": self.voices.get(sv, "en-US-GuyNeural"),
                        "format": s_fmt,
                        "preview": clean_t[:60],
                        "text": clean_t,
                        "warnings": [f for f in flags if clean_t[:20] in f]
                    })

        # Generate SSML lines with clear tags and comments
        ssml_lines = ["<speak>"]
        current_voice = None
        current_comment = None

        for v, text, tag_comment, group_title in final_ssml_blocks:
            comment_line = f"  <!-- {group_title} -->"
            if comment_line != current_comment:
                if current_voice is not None:
                    ssml_lines.append("  </voice>")
                    current_voice = None
                ssml_lines.append(comment_line)
                current_comment = comment_line

            if v != current_voice:
                if current_voice is not None:
                    ssml_lines.append("  </voice>")
                v_name = self.voices.get(v, self.voices[1])
                ssml_lines.append(f'  <voice name="{v_name}">')
                current_voice = v

            ssml_lines.append(f'    <prosody rate="{self.rate}">{text}</prosody>')

        if current_voice is not None:
            ssml_lines.append("  </voice>")
        ssml_lines.append("</speak>")

        full_ssml = "\n".join(ssml_lines)

        # Estimated duration formula from AGENT_GOREV_LISTESI_v2.md §7:
        # sum of break times + word_count * 0.55 sec
        est_duration = total_silence_sec + (total_word_count * 0.55)

        return {
            "success": True,
            "ssml": full_ssml,
            "items_count": len(items),
            "audit_table": audit_table,
            "warnings": flags,
            "stats": {
                "total_questions": len(items),
                "total_words": total_word_count,
                "total_silence_sec": round(total_silence_sec, 1),
                "estimated_duration_sec": round(est_duration, 1),
                "prosody_rate": self.rate,
                "voices": self.voices
            }
        }

    def generate_audit_markdown(self, result: Dict[str, Any], title: str = "Listening_Exam") -> str:
        """Generate human-readable format audit report (_denetim.md)."""
        stats = result.get("stats", {})
        lines = [
            f"# Biçim Denetim Raporu: {title}",
            "",
            f"Madde Sayısı: **{stats.get('total_questions', 0)}**",
            f"- **Tahmini Süre:** ~{int(stats.get('estimated_duration_sec', 0))} saniye",
            f"- **Konuşma Hızı:** `<prosody rate=\"{self.rate}\">`",
            f"- **Ses Dağılımı:** Ses 1 ({self.voices.get(1)}), Ses 2 ({self.voices.get(2)}), Ses 3 ({self.voices.get(3)})",
            "",
            "| Madde | Ses | Seslendirici | Biçim | Metin (İlk 60 Karakter) |",
            "|---|---|---|---|---|"
        ]

        for row in result.get("audit_table", []):
            item_val = row["item"]
            v_label = row["voice_label"]
            v_name = row["voice_name"]
            fmt = row["format"]
            prev = row["preview"].replace("|", "\\|")
            lines.append(f"| {item_val} | {v_label} | {v_name} | {fmt} | {prev} |")

        lines.extend(["", "## Uyarılar ve Onay Gerekenler", ""])
        warnings = result.get("warnings", [])
        if warnings:
            for w in warnings:
                lines.append(f"- ⚠️ {w}")
        else:
            lines.append("- ✅ Sorunsuz / Uyarı yok")

        return "\n".join(lines)
