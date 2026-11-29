"""SSML Processor and Listening Exam Synthesis Engine.
Converts raw questions/paragraphs into standardized SSML and synthesizes
high-precision listening exam audio files with exact silence intervals.
"""

import os
import re
import copy
import json
import html
import zipfile
import logging
import tempfile
from typing import List, Dict, Any, Tuple, Optional
from pydub import AudioSegment

from tts_engine.base import BaseTTSProvider, SynthesisConfig, TTSVoice
from tts_engine.offline_sapi import OfflineSapiTTS
from tts_engine.neural_edge import NeuralEdgeTTS
from tts_engine.piper_tts import PiperTTS
from tts_engine.audio_composer import trim_edge_silence

logger = logging.getLogger(__name__)


def escape_xml_text(text: str) -> str:
    """Escape &, <, > characters for well-formed SSML XML.
    Avoids double-escaping existing entities like &amp;, &lt;, &gt;, &quot;, &apos;, &#...;
    """
    if not text:
        return ""
    # Escape & that is not already part of a valid XML entity
    escaped = re.sub(r'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', '&amp;', text)
    escaped = escaped.replace('<', '&lt;').replace('>', '&gt;')
    return escaped


def _clean_ssml_text_chunk(chunk: str) -> str:
    """Helper to strip tags, replace <sub> with alias, and unescape entities."""
    if not chunk:
        return ""
    # Replace <sub alias="...">word</sub> with alias
    text = re.sub(r'<sub\s+alias=["\']([^"\']+)["\'][^>]*>.*?<\/sub>', r'\1', chunk, flags=re.IGNORECASE)
    # Strip any remaining XML/HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    # Unescape all entities (&amp;, &apos;, &quot;, &#39;, etc.)
    text = html.unescape(text)
    # Normalize internal whitespace
    return " ".join(text.split()).strip()


def parse_time_to_ms(time_str: str) -> int:
    """Parse time string like '1s', '10s', '500ms', '1.5s' into milliseconds."""
    m = re.search(r'(\d+(?:\.\d+)?)\s*(ms|s)?', time_str.strip(), re.IGNORECASE)
    if not m:
        return 1000
    val = float(m.group(1))
    unit = (m.group(2) or 's').lower()
    if unit == 'ms':
        return int(val)
    return int(val * 1000)


def format_break_tags(total_seconds: float) -> str:
    """Format total silence seconds into compliant SSML break tags.
    Splits durations longer than 10s into consecutive 10s tags for cross-platform TTS compatibility.
    E.g. 20s -> '<break time="10s"/><break time="10s"/>'
    """
    if total_seconds <= 0:
        return ""

    if total_seconds <= 10.0:
        if float(int(total_seconds)) == total_seconds:
            return f'<break time="{int(total_seconds)}s"/>'
        return f'<break time="{total_seconds:.1f}s"/>'

    tags = []
    remaining = float(total_seconds)
    while remaining > 10.0:
        tags.append('<break time="10s"/>')
        remaining -= 10.0

    if remaining > 0.05:
        if float(int(remaining)) == remaining:
            tags.append(f'<break time="{int(remaining)}s"/>')
        else:
            tags.append(f'<break time="{remaining:.1f}s"/>')

    return "".join(tags)


def parse_prosody_rate(rate_str: str) -> float:
    """Extract prosody rate factor from string (e.g. '0.95', '0,95', '95%', '-5%', 'slow')."""
    if not rate_str:
        return 0.95
    cleaned = rate_str.strip().lower().replace(',', '.')
    # Relative percentage e.g. "-5%" or "+10%"
    if cleaned.startswith(('-', '+')) and cleaned.endswith('%'):
        try:
            offset = float(cleaned.rstrip('%')) / 100.0
            return max(0.4, min(2.5, 1.0 + offset))
        except ValueError:
            pass
    # Absolute percentage e.g. "95%"
    if cleaned.endswith('%'):
        try:
            return max(0.4, min(2.5, float(cleaned.rstrip('%')) / 100.0))
        except ValueError:
            pass
    # Standard keyword rates
    keywords = {
        'x-slow': 0.65,
        'slow': 0.80,
        'medium': 1.0,
        'default': 1.0,
        'fast': 1.20,
        'x-fast': 1.40
    }
    if cleaned in keywords:
        return keywords[cleaned]
    # Direct float e.g. "0.95" or "0,95"
    try:
        return max(0.4, min(2.5, float(cleaned)))
    except ValueError:
        return 0.95


MARKUP_PATTERN = re.compile(
    r'(?P<bold>\*\*(?:[^*]|\*(?!\*))+\*\*)|'
    r'(?P<bold_u>__(?:[^_]|_(?!_))+__)|'
    r'(?P<bold_html><(?:b|strong)\b[^>]*>[\s\S]*?<\/(?:b|strong)>)|'
    r'(?P<italic>\*(?:[^*])+\*)|'
    r'(?P<italic_u>_(?:[^_])+_)|'
    r'(?P<italic_html><(?:i|em)\b[^>]*>[\s\S]*?<\/(?:i|em)>)',
    re.IGNORECASE
)


def parse_multivoice_markup(raw_text: str) -> List[Dict[str, Any]]:
    """Parse text containing markdown or HTML bold/italic formatting into structured questions.

    Rules:
    - Normal text -> Voice 1
    - Bold text (**...**, <b>...</b>, <strong>...</strong>) -> Voice 2
    - Italic text (*...*, _..._, <i>...</i>, <em>...</em>) -> Voice 3
    - Questions are separated by blank lines, explicit numbering (1., 2.), or
      whenever the voice cycles back to Voice 1 after Voice 2 or Voice 3.
    """
    raw_text = raw_text.strip()
    if not raw_text:
        return []

    # Normalize escaped newlines if passed from CLI or JSON
    if "\\n" in raw_text:
        raw_text = raw_text.replace("\\r\\n", "\n").replace("\\n", "\n")

    # If no markup is present, preserve legacy line/paragraph/numbered splitting
    if not MARKUP_PATTERN.search(raw_text):
        lines = raw_text.splitlines()
        num_pattern = re.compile(r'^\s*(?:(?:Question|Soru|Q)\s*)?(\d+)[\.\)\-:]\s*(.*)$', re.IGNORECASE)
        has_numbered_lines = any(num_pattern.match(l) for l in lines if l.strip())

        questions: List[Dict[str, Any]] = []
        if has_numbered_lines:
            current_idx = None
            current_parts = []
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                m = num_pattern.match(stripped)
                if m:
                    if current_idx is not None and current_parts:
                        questions.append({'index': current_idx, 'segments': [{'voice_id': 1, 'text': " ".join(current_parts)}]})
                        current_parts = []
                    current_idx = int(m.group(1))
                    rest = m.group(2).strip()
                    if rest:
                        current_parts.append(rest)
                else:
                    if current_idx is not None:
                        current_parts.append(stripped)
                    else:
                        current_idx = len(questions) + 1
                        current_parts.append(stripped)
            if current_idx is not None and current_parts:
                questions.append({'index': current_idx, 'segments': [{'voice_id': 1, 'text': " ".join(current_parts)}]})
        else:
            blocks = [p.strip() for p in re.split(r'\n\s*\n', raw_text) if p.strip()]
            if len(blocks) == 1 and '\n' in blocks[0]:
                blocks = [l.strip() for l in blocks[0].splitlines() if l.strip()]
            for idx, block in enumerate(blocks, start=1):
                clean_block = " ".join(block.split())
                questions.append({'index': idx, 'segments': [{'voice_id': 1, 'text': clean_block}]})
        return questions

    # Multi-voice markup mode:
    # If there are blank lines, split into blocks
    blocks = re.split(r'\n\s*\n', raw_text)
    if len(blocks) == 1 and '\n' in blocks[0]:
        num_pattern = re.compile(r'^\s*(?:(?:Question|Soru|Q)\s*)?(\d+)[\.\)\-:]\s*(.*)$', re.IGNORECASE)
        lines = [l for l in blocks[0].splitlines() if l.strip()]
        if any(num_pattern.match(l) for l in lines):
            blocks = lines

    questions: List[Dict[str, Any]] = []
    current_q_idx = 1
    num_re = re.compile(r'^\s*(?:(?:Question|Soru|Q)\s*)?(\d+)[\.\)\-:]\s*(.*)$', re.IGNORECASE | re.DOTALL)

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        tokens: List[Tuple[int, str, bool]] = []
        last_idx = 0
        for m in MARKUP_PATTERN.finditer(block):
            start, end = m.span()
            if start > last_idx:
                prefix = block[last_idx:start]
                # If trailing punctuation immediately follows previous bold/italic token, attach it to that token
                if tokens and tokens[-1][0] in (2, 3):
                    m_punct = re.match(r'^([.,!?;:]+)\s*', prefix)
                    if m_punct:
                        tokens[-1] = (tokens[-1][0], tokens[-1][1] + m_punct.group(1), tokens[-1][2])
                        prefix = prefix[m_punct.end():]
                # Only add prefix if it contains actual alphanumeric/word characters
                if prefix.strip() and re.search(r'\w', prefix):
                    tokens.append((1, prefix.strip(), '\n' in prefix))

            val = m.group()
            v_idx = 2 if (m.group('bold') or m.group('bold_u') or m.group('bold_html')) else 3

            # Clean outer delimiters cleanly without leaving trailing underscores or artifacts
            clean = val
            for pfx, sfx in [('**', '**'), ('__', '__'), ('*', '*'), ('_', '_')]:
                if clean.startswith(pfx) and clean.endswith(sfx) and len(clean) >= len(pfx) + len(sfx):
                    clean = clean[len(pfx):-len(sfx)]
                    break
            clean = re.sub(r'^<(?:b|strong|i|em)\b[^>]*>|<\/(?:b|strong|i|em)>$', '', clean, flags=re.IGNORECASE).strip()
            if clean:
                tokens.append((v_idx, clean, False))
            last_idx = end

        if last_idx < len(block):
            suffix = block[last_idx:]
            # Attach closing punctuation to previous bold/italic token if present
            if tokens and tokens[-1][0] in (2, 3):
                m_punct = re.match(r'^([.,!?;:]+)\s*', suffix)
                if m_punct:
                    tokens[-1] = (tokens[-1][0], tokens[-1][1] + m_punct.group(1), tokens[-1][2])
                    suffix = suffix[m_punct.end():]
            if suffix.strip() and re.search(r'\w', suffix):
                tokens.append((1, suffix.strip(), '\n' in suffix))

        q_segments: List[Dict[str, Any]] = []
        has_v2_or_v3 = False

        for v_id, text, had_nl in tokens:
            m_num = num_re.match(text)
            explicit_num = int(m_num.group(1)) if m_num else None
            clean_text = m_num.group(2).strip() if m_num else text

            if explicit_num is not None and not q_segments:
                current_q_idx = explicit_num

            # Trigger a new question if:
            # 1. An explicit number appears and is different from current index
            # 2. Or Voice 1 appears after Voice 2 or Voice 3 was used
            if q_segments and (explicit_num is not None or (v_id == 1 and has_v2_or_v3)):
                questions.append({'index': current_q_idx, 'segments': q_segments})
                current_q_idx = explicit_num if explicit_num is not None else current_q_idx + 1
                q_segments = []
                has_v2_or_v3 = False

            if v_id in (2, 3):
                has_v2_or_v3 = True

            # If text has no word characters (e.g. only punctuation/number stripped), do not append empty segment
            if not clean_text or not re.search(r'\w', clean_text):
                continue

            # If previous segment had the same voice_id and no explicit newline split, merge text
            if q_segments and q_segments[-1]['voice_id'] == v_id and not had_nl:
                q_segments[-1]['text'] += ' ' + clean_text
            else:
                q_segments.append({'voice_id': v_id, 'text': clean_text})

        if q_segments:
            questions.append({'index': current_q_idx, 'segments': q_segments})
            current_q_idx += 1

    return questions


def raw_questions_to_ssml(
    raw_text: str,
    prosody_rate: str = "0.95",
    intro_break: str = "1s",
    answer_break_sec: float = 20.0,
    inter_voice_break: str = "1s",
    voice1: str = "en-US-GuyNeural",
    voice2: str = "en-US-JennyNeural",
    voice3: str = "en-GB-RyanNeural"
) -> str:
    """Convert raw questions into standardized multi-voice SSML.
    
    Structure:
    <speak>
      <!-- Soru 1 -->
      <voice name="en-US-GuyNeural">
        <prosody rate="0.95">
          1. <break time="1s"/> he is young <break time="1s"/>
        </prosody>
      </voice>
      <voice name="en-US-JennyNeural">
        <prosody rate="0.95">
          she is beautiful <break time="1s"/>
        </prosody>
      </voice>
      <voice name="en-GB-RyanNeural">
        <prosody rate="0.95">
          they are old <break time="10s"/><break time="10s"/>
        </prosody>
      </voice>
      <!-- Soru 2 -->
      <voice name="en-US-GuyNeural">
        <prosody rate="0.95">
          2. <break time="1s"/> we are still here <break time="10s"/><break time="10s"/>
        </prosody>
      </voice>
    </speak>
    """
    raw_text = raw_text.strip()
    v1 = voice1 or "en-US-GuyNeural"
    if not raw_text:
        return f'<speak>\n  <voice name="{v1}">\n    <prosody rate="{prosody_rate}">\n \n    </prosody>\n  </voice>\n</speak>'

    questions = parse_multivoice_markup(raw_text)
    if not questions:
        return f'<speak>\n  <voice name="{v1}">\n    <prosody rate="{prosody_rate}">\n \n    </prosody>\n  </voice>\n</speak>'

    voice_map = {
        1: v1,
        2: voice2 or "en-US-JennyNeural",
        3: voice3 or "en-GB-RyanNeural"
    }

    answer_tags = format_break_tags(answer_break_sec)
    intro_clean = (intro_break or "").strip().lower()
    if intro_clean in ["", "0", "0s", "0ms"]:
        intro_tag = ""
    else:
        intro_tag = f'<break time="{intro_break}"/>' if not intro_break.startswith('<break') else intro_break

    inter_clean = (inter_voice_break or "").strip().lower()
    if inter_clean in ["", "0", "0s", "0ms"]:
        inter_tag = ""
    else:
        inter_tag = f'<break time="{inter_voice_break}"/>' if not inter_voice_break.startswith('<break') else inter_voice_break

    lines: List[str] = ['<speak>']

    for q in questions:
        idx = q["index"]
        lines.append(f'  <!-- Soru {idx} -->')
        segs = q["segments"]
        total_segs = len(segs)

        for s_idx, seg in enumerate(segs):
            v_name = voice_map.get(seg["voice_id"], voice_map[1])
            # Strip existing break tags to avoid duplication
            clean_seg = re.sub(r'<break[^>]*\/?>', '', seg["text"], flags=re.IGNORECASE)
            clean_seg = " ".join(clean_seg.split()).strip()
            escaped_text = escape_xml_text(clean_seg)

            # First segment in question gets the question number and intro break
            if s_idx == 0:
                if intro_tag:
                    prefix = f"{idx}. {intro_tag} "
                else:
                    prefix = f"{idx}. "
            else:
                prefix = ""

            # Last segment gets the answer/question break tags; earlier segments get inter-voice break
            if s_idx == total_segs - 1:
                suffix = f" {answer_tags}".rstrip() if answer_tags else ""
            else:
                suffix = f" {inter_tag}".rstrip() if inter_tag else ""

            body = f"{prefix}{escaped_text}{suffix}".strip()

            lines.append(f'  <voice name="{v_name}">')
            lines.append(f'    <prosody rate="{prosody_rate}">')
            lines.append(f'      {body}')
            lines.append('    </prosody>')
            lines.append('  </voice>')

    lines.append('</speak>')
    return '\n'.join(lines)


def parse_ssml_for_synthesis(ssml_text: str) -> Tuple[float, List[Dict[str, Any]]]:
    """Parse SSML markup into questions and audio segments (text and silence tokens).
    
    Robustly handles:
    - Multi-voice SSML with <voice name="..."> and <!-- Soru N --> comments
    - Legacy single-voice SSML (<speak><prosody>...)
    - XML declarations (<?xml ...?>), DOCTYPE, and comments (<!-- ... -->)
    - Custom SSML tags (<emphasis>, <sub>, <p>, <s>, <say-as>, etc.)
    - Character entities (&amp;, &quot;, &apos;, &#39;, etc.)
    - Exact silence duration extraction from <break time="...">
    
    Returns:
        Tuple of (prosody_rate_factor, list of question item dicts)
    """
    if not ssml_text or not ssml_text.strip():
        return 0.95, []

    # 1. Extract rate
    prosody_match = re.search(r'<prosody[^>]+rate=["\']([^"\']+)["\']', ssml_text, re.IGNORECASE)
    rate_str = prosody_match.group(1) if prosody_match else "0.95"
    rate_factor = parse_prosody_rate(rate_str)

    break_regex = re.compile(r'(<break\s+[^>]*time=["\']([^"\']+)["\'][^>]*\/?>)', re.IGNORECASE)

    # 2. Check if SSML contains <voice> tags
    has_voices = bool(re.search(r'<voice\b', ssml_text, re.IGNORECASE))

    if has_voices:
        # Match comments like <!-- Soru 1 --> and <voice name="...">...</voice>
        item_re = re.compile(
            r'(?:<!--\s*(?:Soru|Question|Q)\s*(\d+)\s*-->)|'
            r'(<voice\s+name=["\']([^"\']+)["\'][^>]*>([\s\S]*?)<\/voice>)',
            re.IGNORECASE
        )
        q_marker_re = re.compile(r'(?:^|\n)\s*(?:(?:Question|Soru|Item|Q)\s*)?(\d+)[\.\)\-:]\s*', re.IGNORECASE)

        raw_items = []
        voice_order: List[str] = []

        for m in item_re.finditer(ssml_text):
            comment_num = m.group(1)
            if comment_num is not None:
                raw_items.append({'type': 'comment', 'index': int(comment_num)})
                continue

            voice_name = m.group(3)
            voice_body = m.group(4)
            if voice_name not in voice_order:
                voice_order.append(voice_name)
            v_id = min(3, voice_order.index(voice_name) + 1)
            voice_body = re.sub(r'<\/?prosody[^>]*>', '', voice_body, flags=re.IGNORECASE).strip()

            # Check if voice_body contains multiple question markers (e.g. lines 1 to 24 in a single voice tag)
            matches = list(q_marker_re.finditer(voice_body))
            if len(matches) > 1:
                for idx_m, q_m in enumerate(matches):
                    start_p = q_m.start()
                    end_p = matches[idx_m + 1].start() if idx_m + 1 < len(matches) else len(voice_body)
                    q_text = voice_body[start_p:end_p].strip()
                    raw_items.append({
                        'type': 'voice',
                        'voice_name': voice_name,
                        'voice_id': v_id,
                        'explicit_num': int(q_m.group(1)),
                        'body': q_text
                    })
            else:
                explicit_num = None
                if matches:
                    explicit_num = int(matches[0].group(1))
                raw_items.append({
                    'type': 'voice',
                    'voice_name': voice_name,
                    'voice_id': v_id,
                    'explicit_num': explicit_num,
                    'body': voice_body
                })

        questions: List[Dict[str, Any]] = []
        current_q: Optional[Dict[str, Any]] = None
        next_auto_idx = 1
        pending_preamble: List[Dict[str, Any]] = []

        def start_new_question(idx_val: int, is_intro: bool = False, is_outro: bool = False, title: Optional[str] = None):
            nonlocal current_q
            if current_q is not None and current_q['tokens']:
                questions.append(current_q)
            current_q = {
                'index': idx_val,
                'tokens': [],
                'voice_segments': [],
                'raw_line': '',
                'is_intro': is_intro,
                'is_outro': is_outro,
                'title': title or (f"Question {idx_val}" if not is_intro and not is_outro else ("Directions" if is_intro else "Closing"))
            }
            if pending_preamble and not is_intro and not is_outro:
                for pre in pending_preamble:
                    current_q['tokens'].extend(pre['tokens'])
                    current_q['voice_segments'].extend(pre['voice_segments'])
                    current_q['raw_line'] += (" " + pre['raw_line']) if current_q['raw_line'] else pre['raw_line']
                pending_preamble.clear()

        for item in raw_items:
            if item['type'] == 'comment':
                start_new_question(item['index'])
                next_auto_idx = item['index'] + 1
                continue

            voice_name = item['voice_name']
            v_id = item['voice_id']
            explicit_num = item['explicit_num']
            body = item['body']

            tokens = []
            seg_text_parts = []
            last_pos = 0
            for b_match in break_regex.finditer(body):
                start, end = b_match.span()
                if start > last_pos:
                    chunk = body[last_pos:start]
                    txt = _clean_ssml_text_chunk(chunk)
                    if txt:
                        tokens.append({'type': 'text', 'content': txt, 'voice': voice_name, 'voice_id': v_id})
                        seg_text_parts.append(txt)
                time_val = b_match.group(2)
                ms = parse_time_to_ms(time_val)
                tokens.append({'type': 'silence', 'duration_ms': ms})
                last_pos = end

            if last_pos < len(body):
                chunk = body[last_pos:]
                txt = _clean_ssml_text_chunk(chunk)
                if txt:
                    tokens.append({'type': 'text', 'content': txt, 'voice': voice_name, 'voice_id': v_id})
                    seg_text_parts.append(txt)

            clean_seg = ' '.join(seg_text_parts).strip()
            display_text = re.sub(r'^\d+[\.\)\-:]\s*', '', clean_seg).strip()
            seg_dict = {
                'voice': voice_name,
                'voice_id': v_id,
                'text': clean_seg,
                'display_text': display_text or clean_seg
            }

            # Check special blocks (Directions / Intro / Outro)
            is_directions_for_item = bool(re.search(r'Directions\s+for\s+item\s+(\d+)', clean_seg, re.I))
            is_general_directions = bool(re.search(r'(?:Part\s+\d+|Directions\s+for\s+items|Listening\s+(?:Comprehension|Test|Exam)|Quiz\s+Part|Paragraph\s+Listening)', clean_seg, re.I)) and explicit_num is None
            is_end_of_test = bool(re.search(r'(?:This\s+(?:is\s+the\s+end|concludes)|End\s+of\s+(?:the\s+)?(?:test|listening|quiz|examination))', clean_seg, re.I)) and explicit_num is None

            if explicit_num is not None:
                if current_q is None or current_q['index'] != explicit_num or current_q['tokens']:
                    start_new_question(explicit_num)
                    next_auto_idx = explicit_num + 1
            elif is_general_directions and (current_q is None or len(questions) == 0):
                start_new_question(0, is_intro=True, title="Sınav Yönergeleri (Directions)")
            elif is_directions_for_item:
                pending_preamble.append({
                    'tokens': tokens,
                    'voice_segments': [seg_dict],
                    'raw_line': body
                })
                continue
            elif is_end_of_test:
                start_new_question(next_auto_idx, is_outro=True, title="Sınav Kapanışı (End of Test)")
            elif current_q is None:
                start_new_question(next_auto_idx)
                next_auto_idx += 1

            current_q['raw_line'] += (" " + body) if current_q['raw_line'] else body
            current_q['tokens'].extend(tokens)
            current_q['voice_segments'].append(seg_dict)

        if current_q is not None and current_q['tokens']:
            questions.append(current_q)

        # Finalize clean_text and total_silence_ms
        for q in questions:
            clean_parts = [t['content'] for t in q['tokens'] if t['type'] == 'text']
            q['clean_text'] = ' '.join(clean_parts).strip()
            q['total_silence_ms'] = sum(t['duration_ms'] for t in q['tokens'] if t['type'] == 'silence')

        return rate_factor, questions

    # 3. Fallback: Parse legacy single-voice SSML without <voice> tags
    inner = ssml_text
    inner = re.sub(r'<\?xml[^>]*\?>', '', inner, flags=re.IGNORECASE)
    inner = re.sub(r'<!DOCTYPE[^>]*>', '', inner, flags=re.IGNORECASE)
    inner = re.sub(r'<!--[\s\S]*?-->', '', inner)
    inner = re.sub(r'<\/?speak[^>]*>', '', inner, flags=re.IGNORECASE)
    inner = re.sub(r'<\/?prosody[^>]*>', '', inner, flags=re.IGNORECASE)

    q_marker_pattern = re.compile(
        r'(?:^|\n)\s*(?:<p[^>]*>|<item[^>]*>|<s>)?\s*(?:(?:Question|Soru|Q)\s*)?(\d+)[\.\)\-:]\s*',
        re.IGNORECASE
    )
    marker_matches = list(q_marker_pattern.finditer(inner))

    raw_blocks: List[Tuple[int, str, str]] = []

    if marker_matches:
        for i, m in enumerate(marker_matches):
            item_num = int(m.group(1))
            start_pos = m.end()
            end_pos = marker_matches[i + 1].start() if i + 1 < len(marker_matches) else len(inner)
            block_content = inner[start_pos:end_pos].strip()
            # Clean trailing paragraph/sentence closing tags if present
            block_content = re.sub(r'<\/(?:p|item|s)>\s*$', '', block_content, flags=re.IGNORECASE)
            raw_blocks.append((item_num, f"{item_num}.", block_content))
    else:
        # Check for <p>...</p> blocks
        p_matches = re.findall(r'<p[^>]*>([\s\S]*?)<\/p>', inner, flags=re.IGNORECASE)
        if p_matches:
            candidates = p_matches
        else:
            # Paragraph or line mode
            blocks_split = [b.strip() for b in re.split(r'\n\s*\n', inner) if b.strip()]
            if len(blocks_split) == 1 and '\n' in blocks_split[0]:
                candidates = [l.strip() for l in blocks_split[0].splitlines() if l.strip()]
            else:
                candidates = blocks_split

        for idx, block in enumerate(candidates, start=1):
            if not block.strip():
                continue
            m = re.match(r'^\s*(?:(?:Question|Soru|Q)\s*)?(\d+)[\.\)\-:]\s*(.*)$', block, re.IGNORECASE | re.DOTALL)
            if m:
                item_num = int(m.group(1))
                block_content = m.group(2).strip()
                num_prefix = f"{item_num}."
            else:
                item_num = idx
                block_content = block.strip()
                num_prefix = ""
            raw_blocks.append((item_num, num_prefix, block_content))

    parsed_questions = []
    for item_num, num_prefix, block_content in raw_blocks:
        if not block_content and not num_prefix:
            continue

        tokens = []
        if num_prefix:
            tokens.append({"type": "text", "content": num_prefix})

        last_pos = 0
        for match in break_regex.finditer(block_content):
            start, end = match.span()
            if start > last_pos:
                raw_chunk = block_content[last_pos:start]
                txt = _clean_ssml_text_chunk(raw_chunk)
                if txt:
                    tokens.append({"type": "text", "content": txt})

            # Parse silence duration
            time_val = match.group(2)
            duration_ms = parse_time_to_ms(time_val)
            tokens.append({"type": "silence", "duration_ms": duration_ms})
            last_pos = end

        if last_pos < len(block_content):
            raw_chunk = block_content[last_pos:]
            txt = _clean_ssml_text_chunk(raw_chunk)
            if txt:
                tokens.append({"type": "text", "content": txt})

        if not tokens:
            continue

        total_silence_ms = sum(t["duration_ms"] for t in tokens if t["type"] == "silence")
        clean_text_parts = [t["content"] for t in tokens if t["type"] == "text"]
        clean_full_text = " ".join(clean_text_parts)
        clean_full_text = " ".join(clean_full_text.split()).strip()

        parsed_questions.append({
            "index": item_num,
            "raw_line": block_content,
            "clean_text": clean_full_text,
            "tokens": tokens,
            "total_silence_ms": total_silence_ms
        })

    return rate_factor, parsed_questions


class SSMLProcessor:
    """Manages conversion, validation, and multi-track audio synthesis for SSML Listening Exams."""

    def __init__(
        self,
        offline_provider: Optional[BaseTTSProvider] = None,
        edge_provider: Optional[BaseTTSProvider] = None,
        piper_provider: Optional[BaseTTSProvider] = None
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

    def convert_to_ssml(
        self,
        raw_text: str,
        prosody_rate: str = "0.95",
        intro_break: str = "1s",
        answer_break_sec: float = 20.0,
        inter_voice_break: str = "1s",
        voice1: str = "en-US-GuyNeural",
        voice2: str = "en-US-JennyNeural",
        voice3: str = "en-GB-RyanNeural"
    ) -> str:
        """Convert raw questions into standardized SSML."""
        return raw_questions_to_ssml(
            raw_text=raw_text,
            prosody_rate=prosody_rate,
            intro_break=intro_break,
            answer_break_sec=answer_break_sec,
            inter_voice_break=inter_voice_break,
            voice1=voice1,
            voice2=voice2,
            voice3=voice3
        )

    def synthesize_ssml(
        self,
        ssml_text: str,
        output_dir: str,
        config: SynthesisConfig,
        create_master: bool = True,
        create_zip: bool = True
    ) -> Dict[str, Any]:
        """Synthesize SSML into individual question MP3s, master exam MP3, and final ZIP package.
        
        Exact PCM silence is inserted for each <break> tag to guarantee 100% precision.
        """
        rate_factor, questions = parse_ssml_for_synthesis(ssml_text)
        if not questions:
            raise ValueError("No questions or speech content found in SSML.")

        os.makedirs(output_dir, exist_ok=True)
        provider = self.get_provider(config)

        # Clone config with adjusted prosody speech rate
        synth_config = copy.copy(config)
        base_rate = synth_config.rate or 175
        synth_config.rate = int(base_rate * rate_factor)

        # Rate offset for neural edge
        edge_offset_pct = int(round((rate_factor - 1.0) * 100))
        synth_config.rate_percentage = f"{'+' if edge_offset_pct >= 0 else ''}{edge_offset_pct}%"
        synth_config.pitch = config.pitch or "+0Hz"

        question_results: List[Dict[str, Any]] = []
        master_audio = AudioSegment.empty()
        total_duration_ms = 0
        ref_frame_rate = 22050

        # Clean any old question audio files from output_dir to prevent stale artifacts
        try:
            for old_file in os.listdir(output_dir):
                if re.match(r'^q\d+.*?\.(mp3|wav)$', old_file, re.IGNORECASE):
                    try:
                        os.remove(os.path.join(output_dir, old_file))
                    except OSError:
                        pass
        except Exception:
            pass

        # Determine web URL prefix based on output_dir
        subfolder = os.path.basename(os.path.normpath(output_dir))
        url_prefix = f"/output/{subfolder}" if subfolder else "/output/ssml"

        with tempfile.TemporaryDirectory() as tmp_dir:
            for q in questions:
                idx = q["index"]
                clean_text = q["clean_text"]
                # Strip leading number or question prefix from slug
                text_without_num = re.sub(
                    r'^(?:(?:Question|Soru|Q)\s*)?\d+[\.\)\-:]\s*', '', clean_text, flags=re.IGNORECASE
                ).strip()
                slug = re.sub(r'[^a-zA-Z0-9]+', '_', text_without_num.lower()).strip('_')
                slug = slug[:25].strip('_') if slug else f"question_{idx}"
                q_filename = f"q{idx:02d}_{slug}.mp3"
                q_out_path = os.path.join(output_dir, q_filename)

                q_audio = AudioSegment.empty()

                # Synthesize each token in question
                for t_idx, token in enumerate(q["tokens"]):
                    if token["type"] == "silence":
                        silence_ms = token["duration_ms"]
                        if silence_ms > 0:
                            silence_seg = AudioSegment.silent(duration=silence_ms, frame_rate=ref_frame_rate)
                            q_audio += silence_seg
                    elif token["type"] == "text":
                        text_to_speak = token["content"].strip()
                        # Clean any residual tags or XML entities
                        text_to_speak = re.sub(r'<[^>]+>', '', text_to_speak)
                        text_to_speak = html.unescape(text_to_speak)
                        text_to_speak = " ".join(text_to_speak.split())
                        if not text_to_speak:
                            continue

                        tmp_wav = os.path.join(tmp_dir, f"q_{idx}_token_{t_idx}.wav")
                        token_voice = token.get("voice")
                        v_id = token.get("voice_id", 1)
                        token_config = copy.copy(synth_config)

                        if config.engine_name == "piper":
                            clean_tv = (token_voice or "").lower().replace('.onnx', '')
                            try:
                                piper_voice_map = {v.id.lower(): v.id for v in self.piper_provider.get_voices()}
                            except Exception:
                                piper_voice_map = {
                                    "en_us-ryan-medium": "en_US-ryan-medium",
                                    "en_us-lessac-medium": "en_US-lessac-medium",
                                    "tr_tr-dfki-medium": "tr_TR-dfki-medium"
                                }

                            # Exact Piper model match
                            if clean_tv in piper_voice_map:
                                token_config.voice = piper_voice_map[clean_tv]
                            # Explicit known Piper aliases
                            elif clean_tv in ("ryan", "en-ryan"):
                                token_config.voice = "en_US-ryan-medium"
                            elif clean_tv in ("lessac", "en", "english"):
                                token_config.voice = "en_US-lessac-medium"
                            elif clean_tv in ("dfki", "tr", "turkish", "turkce"):
                                token_config.voice = "tr_TR-dfki-medium"
                            else:
                                if v_id == 2:
                                    token_config.voice = "en_US-lessac-medium"
                                elif v_id == 3:
                                    token_config.voice = "tr_TR-dfki-medium"
                                else:
                                    v1_candidate = config.voice if (config.voice and config.voice.lower().replace('.onnx', '') in piper_voice_map) else None
                                    token_config.voice = v1_candidate or "en_US-ryan-medium"
                        elif config.engine_name == "edge":
                            if token_voice and ("neural" in token_voice.lower() or "jenny" in token_voice.lower() or "guy" in token_voice.lower() or "ryan" in token_voice.lower()):
                                token_config.voice = token_voice
                            else:
                                if v_id == 2:
                                    token_config.voice = "en-US-JennyNeural"
                                elif v_id == 3:
                                    token_config.voice = "en-GB-RyanNeural"
                                else:
                                    token_config.voice = config.voice or "en-US-GuyNeural"
                        else:
                            if token_voice:
                                token_config.voice = token_voice

                        try:
                            provider.synthesize_to_wav(text_to_speak, tmp_wav, token_config)
                            seg = AudioSegment.from_wav(tmp_wav)
                            ref_frame_rate = seg.frame_rate
                            trimmed = trim_edge_silence(seg)
                            q_audio += trimmed
                        except Exception as e:
                            logger.error(f"Error synthesizing text token '{text_to_speak}': {e}")
                            continue

                if len(q_audio) == 0:
                    q_audio = AudioSegment.silent(duration=500, frame_rate=ref_frame_rate)

                # Export individual question audio
                fmt = config.audio_format.lower()
                if fmt == "mp3":
                    q_audio.export(q_out_path, format="mp3", bitrate=config.mp3_bitrate)
                else:
                    q_audio.export(q_out_path, format="wav")

                q_duration = len(q_audio)
                total_duration_ms += q_duration

                if create_master:
                    master_audio += q_audio

                question_results.append({
                    "index": idx,
                    "title": q.get("title") or (f"Question {idx}" if not q.get("is_intro") and not q.get("is_outro") else ("Directions" if q.get("is_intro") else "Closing")),
                    "is_intro": q.get("is_intro", False),
                    "is_outro": q.get("is_outro", False),
                    "filename": q_filename,
                    "audio_path": q_out_path,
                    "audio_url": f"{url_prefix}/{q_filename}",
                    "duration_ms": q_duration,
                    "silence_ms": q["total_silence_ms"],
                    "text": clean_text
                })

        exam_questions_count = len([q for q in question_results if not q.get("is_intro") and not q.get("is_outro")]) or len(question_results)

        # Save SSML file to output
        ssml_file_path = os.path.join(output_dir, "exam.ssml")
        with open(ssml_file_path, "w", encoding="utf-8") as f:
            f.write(ssml_text)

        # Export Master Audio if requested
        master_path = None
        master_url = None
        if create_master and len(master_audio) > 0:
            master_path = os.path.join(output_dir, "listening_exam_master.mp3")
            master_audio.export(master_path, format="mp3", bitrate=config.mp3_bitrate)
            master_url = f"{url_prefix}/listening_exam_master.mp3"

        # Save manifest.json
        manifest_path = os.path.join(output_dir, "manifest.json")
        manifest_data = {
            "type": "ssml_listening_exam",
            "total_questions": exam_questions_count,
            "total_duration_sec": round(total_duration_ms / 1000.0, 2),
            "prosody_rate": rate_factor,
            "engine": config.engine_name,
            "voice": config.voice,
            "master_file": "listening_exam_master.mp3",
            "questions": question_results
        }
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2, ensure_ascii=False)

        # Create ZIP package
        zip_path = None
        zip_url = None
        if create_zip:
            zip_path = os.path.join(output_dir, "listening_exam_audio.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for q in question_results:
                    if os.path.exists(q["audio_path"]):
                        zf.write(q["audio_path"], arcname=q["filename"])
                if master_path and os.path.exists(master_path):
                    zf.write(master_path, arcname="listening_exam_master.mp3")
                if os.path.exists(ssml_file_path):
                    zf.write(ssml_file_path, arcname="exam.ssml")
                if os.path.exists(manifest_path):
                    zf.write(manifest_path, arcname="manifest.json")
            zip_url = f"{url_prefix}/listening_exam_audio.zip"

        return {
            "success": True,
            "total_questions": exam_questions_count,
            "total_duration_ms": total_duration_ms,
            "prosody_rate": rate_factor,
            "master_path": master_path,
            "master_url": master_url,
            "zip_path": zip_path,
            "zip_url": zip_url,
            "ssml_url": f"{url_prefix}/exam.ssml",
            "questions": question_results
        }
