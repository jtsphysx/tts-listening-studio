#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI Interface for Local & Colab TTS Studio with Whisper Verification.
Enables offline synthesis, pause insertion, batch MP3 generation, and Whisper verification.
"""

import os
import sys
import argparse
import json
from pathlib import Path

# Fix encoding on Windows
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
    raw_questions_to_ssml
)


def list_voices():
    print("=" * 65)
    print("🎙️  AVAILABLE TTS VOICES")
    print("=" * 65)

    offline = OfflineSapiTTS()
    print("\n[1] Local 100% Offline Voices (SAPI5 / System):")
    for v in offline.get_voices():
        print(f"  • ID: {v.id}")
        print(f"    Name: {v.name} | Lang: {v.language} | Gender: {v.gender}")

    piper = PiperTTS()
    print("\n[2] Piper Local Neural Voices (100% Offline AI):")
    for v in piper.get_voices():
        print(f"  • ID: {v.id}")
        print(f"    Name: {v.name} | Lang: {v.language} | Gender: {v.gender} | Info: {v.description}")

    edge = NeuralEdgeTTS()
    print("\n[3] Neural Voices (Edge TTS - High Quality Online):")
    for v in edge.get_voices():
        print(f"  • ID: {v.id}")
        print(f"    Name: {v.name} | Lang: {v.language} | Info: {v.description}")
    print("=" * 65)


def load_preset(preset_name: str) -> list:
    base_dir = Path(__file__).parent / "presets"
    if preset_name in ["atc_landing", "landing"]:
        preset_file = base_dir / "atc_landing_set.txt"
    elif preset_name in ["listening_exam", "exam", "10_questions"]:
        preset_file = base_dir / "listening_exam_10_questions.txt"
    elif preset_name in ["multivoice", "dialogue"]:
        preset_file = base_dir / "multivoice_dialogue_exam.txt"
    elif preset_name in ["phraseology", "aviation"]:
        json_file = base_dir / "aviation_phraseology.json"
        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            return [item["text"] for item in data]
    else:
        preset_file = base_dir / "custom_input_example.txt"

    with open(preset_file, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return lines


def main():
    parser = argparse.ArgumentParser(
        description="Local & Colab TTS Studio with Whisper Verification and Pause Insertion"
    )
    parser.add_argument("--text", "-t", type=str, help="Single text phrase to synthesize")
    parser.add_argument("--file", "-f", type=str, help="Text or JSON file containing lines to synthesize in batch")
    parser.add_argument("--preset", "-p", choices=["atc_landing", "phraseology", "example", "listening_exam", "exam", "multivoice", "dialogue"], help="Use built-in preset")
    parser.add_argument("--ssml", type=str, help="SSML file path or raw SSML string to synthesize directly")
    parser.add_argument("--convert-to-ssml", type=str, help="Convert a questions file or text into standard SSML format")
    parser.add_argument("--prosody-rate", type=str, default="0.95", help="SSML prosody speech rate (default: 0.95)")
    parser.add_argument("--intro-break", type=str, default="1s", help="SSML intro pause before each question (default: 1s)")
    parser.add_argument("--answer-break", type=float, default=20.0, help="SSML thinking/answer pause in seconds (default: 20)")
    parser.add_argument("--inter-voice-break", type=str, default="1s", help="SSML pause between voices within the same question (default: 1s)")
    parser.add_argument("--voice1", type=str, default="en-US-GuyNeural", help="Voice 1 (Normal text)")
    parser.add_argument("--voice2", type=str, default="en-US-JennyNeural", help="Voice 2 (Bold text)")
    parser.add_argument("--voice3", type=str, default="en-GB-RyanNeural", help="Voice 3 (Italic text)")
    parser.add_argument("--word-pause", type=int, default=0, help="Pause between words in milliseconds (e.g. 300)")
    parser.add_argument("--sentence-pause", type=int, default=600, help="Pause between sentences in milliseconds")
    parser.add_argument("--engine", choices=["offline", "edge", "piper"], default="offline", help="TTS Engine: offline (SAPI5), edge (neural), or piper (local offline neural)")
    parser.add_argument("--voice", type=str, default=None, help="Voice name or ID")
    parser.add_argument("--rate", type=int, default=175, help="Speech rate in words per minute")
    parser.add_argument("--volume", type=float, default=1.0, help="Volume 0.0 to 1.0")
    parser.add_argument("--output-dir", "-o", type=str, default="output", help="Output directory for generated files")
    parser.add_argument("--output-name", type=str, default="speech.mp3", help="Output filename for single text mode")
    parser.add_argument("--format", choices=["mp3", "wav"], default="mp3", help="Audio output format")
    parser.add_argument("--whisper-verify", action="store_true", help="Run Whisper STT verification and calculate accuracy/WER")
    parser.add_argument("--whisper-model", type=str, default="tiny", help="Whisper model: tiny, base, small, medium, turbo")
    parser.add_argument("--no-master", action="store_true", help="Disable generation of merged master audio file")
    parser.add_argument("--no-zip", action="store_true", help="Disable generation of ZIP bundle")
    parser.add_argument("--list-voices", action="store_true", help="List all available voices and exit")

    args = parser.parse_args()

    if args.list_voices:
        list_voices()
        return

    if args.convert_to_ssml:
        raw_content = ""
        if os.path.exists(args.convert_to_ssml):
            with open(args.convert_to_ssml, "r", encoding="utf-8") as f:
                raw_content = f.read()
        else:
            raw_content = args.convert_to_ssml

        v1 = args.voice1
        v2 = args.voice2
        v3 = args.voice3
        if args.engine == "piper" and args.voice1 == "en-US-GuyNeural":
            v1 = "en_US-ryan-medium"
            v2 = "en_US-lessac-medium"
            v3 = "tr_TR-dfki-medium"

        ssml = raw_questions_to_ssml(
            raw_text=raw_content,
            prosody_rate=args.prosody_rate,
            intro_break=args.intro_break,
            answer_break_sec=args.answer_break,
            inter_voice_break=args.inter_voice_break,
            voice1=v1,
            voice2=v2,
            voice3=v3
        )
        print(ssml)
        return

    if args.ssml:
        ssml_content = ""
        if os.path.exists(args.ssml):
            with open(args.ssml, "r", encoding="utf-8") as f:
                ssml_content = f.read()
        else:
            ssml_content = args.ssml

        output_dir = os.path.abspath(args.output_dir)
        os.makedirs(output_dir, exist_ok=True)

        print("=" * 65)
        print("🎯 SSML LISTENING EXAM SYNTHESIS")
        print(f"⚙️  Motor: {args.engine.upper()} | Hız: {args.prosody_rate}")
        print(f"📁 Çıktı Dizini: {output_dir}")
        print("=" * 65)

        proc = SSMLProcessor()
        cfg = SynthesisConfig(
            engine_name=args.engine,
            voice=args.voice,
            rate=args.rate,
            audio_format=args.format
        )
        result = proc.synthesize_ssml(
            ssml_text=ssml_content,
            output_dir=output_dir,
            config=cfg,
            create_master=not args.no_master,
            create_zip=not args.no_zip
        )

        print(f"✅ Soru Sayısı : {result['total_questions']}")
        print(f"⏱️  Toplam Süre : {result['total_duration_ms'] / 1000.0:.2f} sn")
        if result.get('master_path'):
            print(f"🎧 Master Sınav : {result['master_path']}")
        if result.get('zip_path'):
            print(f"📦 ZIP Paketi   : {result['zip_path']}")
        return

    config = SynthesisConfig(
        engine_name=args.engine,
        voice=args.voice,
        rate=args.rate,
        volume=args.volume,
        word_pause_ms=args.word_pause,
        sentence_pause_ms=args.sentence_pause,
        audio_format=args.format
    )

    verifier = WhisperVerifier(model_name=args.whisper_model) if args.whisper_verify else None
    composer = AudioComposer()

    # Determine input mode
    texts = []
    if args.text:
        texts = [args.text]
    elif args.file:
        if not os.path.exists(args.file):
            print(f"[HATA] Belirtilen dosya bulunamadı: {args.file}")
            sys.exit(1)
        if args.file.endswith(".json"):
            with open(args.file, "r", encoding="utf-8") as f:
                data = json.load(f)
                texts = [item["text"] if isinstance(item, dict) else str(item) for item in data]
        else:
            with open(args.file, "r", encoding="utf-8") as f:
                texts = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    elif args.preset:
        texts = load_preset(args.preset)
        print(f"📌 '{args.preset}' hazır şablonu yüklendi ({len(texts)} satır)")
    else:
        print("[BİLGİ] Girdi belirtilmediği için varsayılan ATC Landing seti işleniyor...")
        texts = load_preset("atc_landing")

    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)

    print("=" * 65)
    print("🚀 LOCAL & COLAB TTS AUDIO STUDIO")
    engine_label = 'Piper Neural (100% Çevrimdışı AI)' if config.engine_name == 'piper' else ('100% Yerel / Çevrimdışı / Ücretsiz' if config.engine_name == 'offline' else 'Neural Edge')
    print(f"⚙️  Motor            : {config.engine_name.upper()} ({engine_label})")
    print(f"⏱️  Kelime Boşluğu  : {config.word_pause_ms} ms")
    print(f"⏱️  Cümle Boşluğu   : {config.sentence_pause_ms} ms")
    print(f"📁 Çıktı Dizini     : {output_dir}")
    print(f"📊 Toplam Metin     : {len(texts)} adet")
    print("=" * 65)

    if len(texts) == 1 and not args.file and not args.preset:
        # Single file mode
        single_output = os.path.join(output_dir, args.output_name)
        print(f"\n⏳ Ses üretiliyor: '{texts[0]}'")
        out_path, dur_ms, words = composer.compose_speech(texts[0], single_output, config)
        print(f"✅ Başarıyla üretildi: {out_path}")
        print(f"⏱️  Süre: {dur_ms / 1000.0:.2f}s | Kelime: {words}")

        if args.whisper_verify:
            print("\n🎙️  Whisper AI ile doğrulama yapılıyor...")
            v_res = verifier.verify_audio(out_path, reference_text=texts[0])
            print(f"   -> Algılanan Metin: {v_res['transcription']}")
            print(f"   -> Doğruluk Oranı : %{v_res['accuracy_pct']} (WER: {v_res['wer']})")
            print(f"   -> Altyazı (SRT)  : {v_res['srt_path']}")
    else:
        # Batch mode
        batch_processor = BatchProcessor(composer=composer, verifier=verifier)
        print(f"\n⏳ Toplu MP3 üretimi başlatılıyor ({len(texts)} satır)...")
        result = batch_processor.process_texts(
            texts=texts,
            output_dir=output_dir,
            config=config,
            create_master=not args.no_master,
            create_zip=not args.no_zip,
            verify_with_whisper=args.whisper_verify
        )

        print("\n" + "=" * 65)
        print(f"🎉 TOPLU MP3 SETİ TAMAMLANDI!")
        print(f"   • Üretilen MP3 Adedi : {len(result.items)}")
        print(f"   • Toplam Süre        : {result.total_duration_ms / 1000.0:.2f} saniye")
        if result.master_audio_path:
            print(f"   • Birleşik Master MP3: {result.master_audio_path}")
        if result.zip_archive_path:
            print(f"   • 📦 Final Seti ZIP  : {result.zip_archive_path}")
        if result.manifest_path:
            print(f"   • 📄 Rapor/Manifest  : {result.manifest_path}")
        print("=" * 65)


if __name__ == "__main__":
    main()
