"""Piper Neural Offline TTS Provider.
Runs 100% locally on user machine using Piper ONNX models without internet or API keys.
"""

import os
import sys
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional
from tts_engine.base import BaseTTSProvider, TTSVoice, SynthesisConfig

logger = logging.getLogger(__name__)

DEFAULT_PIPER_DIR = Path.home() / "piper"
DEFAULT_PYTHON_PATH = str(DEFAULT_PIPER_DIR / ".venv" / "Scripts" / "python.exe")
DEFAULT_RUNNER_PATH = str(Path.home() / ".gemini" / "config" / "skills" / "pipertts" / "scripts" / "run_piper.py")
DEFAULT_VOICES_DIR = str(DEFAULT_PIPER_DIR / "voices")

def resolve_piper_environment():
    """Dynamically resolve Piper python, runner, and voices directory.
    Supports both local development and self-contained portable distribution folders.
    """
    candidates = []
    if os.environ.get("PIPER_DIR"):
        candidates.append(Path(os.environ["PIPER_DIR"]))

    # Check executable location (for portable distribution)
    exe_dir = Path(sys.executable).parent
    candidates.append(exe_dir / "piper")
    candidates.append(exe_dir.parent / "piper")

    # Check current working directory
    cwd = Path.cwd()
    candidates.append(cwd / "piper")

    # Check script / module location
    try:
        mod_dir = Path(__file__).resolve().parent.parent
        candidates.append(mod_dir / "piper")
    except Exception:
        pass

    # Check user home directory
    candidates.append(DEFAULT_PIPER_DIR)

    for pdir in candidates:
        if not pdir.exists():
            continue
        py_exe = pdir / ".venv" / "Scripts" / "python.exe"
        if py_exe.exists():
            # Check runner script in pdir or fallback
            runner = pdir / "run_piper.py"
            if not runner.exists():
                runner = pdir / "scripts" / "run_piper.py"
            if not runner.exists():
                runner = Path(DEFAULT_RUNNER_PATH)

            voices = pdir / "voices"
            return str(py_exe), str(runner), str(voices)

    return DEFAULT_PYTHON_PATH, DEFAULT_RUNNER_PATH, DEFAULT_VOICES_DIR

POPULAR_PIPER_VOICES = [
    TTSVoice("en_US-ryan-medium", "Ryan (US Male Neural)", "en-US", "male", True, "Clear American English male voice (Piper)"),
    TTSVoice("en_US-lessac-medium", "Lessac (US Female Neural)", "en-US", "female", True, "Clear American English female voice (Piper)"),
    TTSVoice("tr_TR-dfki-medium", "DFKI (Turkish Female Neural)", "tr-TR", "female", True, "Doğal Türkçe Kadın Sesi (Piper)"),
]


class PiperTTS(BaseTTSProvider):
    """Local offline Neural TTS backend utilizing Piper."""

    def __init__(
        self,
        python_path: Optional[str] = None,
        runner_path: Optional[str] = None,
        voices_dir: Optional[str] = None
    ):
        dyn_py, dyn_run, dyn_voices = resolve_piper_environment()
        self.python_path = python_path or os.environ.get("PIPER_PYTHON", dyn_py)
        self.runner_path = runner_path or os.environ.get("PIPER_RUNNER", dyn_run)
        self.voices_dir = voices_dir or os.environ.get("PIPER_VOICES_DIR", dyn_voices)
        self._cached_voices: Optional[List[TTSVoice]] = None

    @classmethod
    def is_available(cls, python_path: Optional[str] = None, runner_path: Optional[str] = None) -> bool:
        dyn_py, dyn_run, _ = resolve_piper_environment()
        py_path = python_path or os.environ.get("PIPER_PYTHON", dyn_py)
        run_path = runner_path or os.environ.get("PIPER_RUNNER", dyn_run)
        return os.path.exists(py_path) and os.path.exists(run_path)
        return os.path.exists(py_path) and os.path.exists(run_path)

    def get_voices(self) -> List[TTSVoice]:
        """Discover locally installed Piper voice models."""
        if self._cached_voices is not None:
            return self._cached_voices

        voices: List[TTSVoice] = []
        known_ids = set()

        # Add pre-defined popular models first
        for v in POPULAR_PIPER_VOICES:
            voices.append(v)
            known_ids.add(v.id.lower())

        # Scan voices directory for additional .onnx models
        if os.path.exists(self.voices_dir):
            try:
                for entry in sorted(os.listdir(self.voices_dir)):
                    if entry.lower().endswith(".onnx"):
                        stem = entry[:-5]
                        if stem.lower() in known_ids:
                            continue

                        # Infer language and gender
                        lang = "en-US"
                        lower_stem = stem.lower()
                        if "tr_tr" in lower_stem or "tr-" in lower_stem or "turkish" in lower_stem:
                            lang = "tr-TR"
                        elif "en_gb" in lower_stem or "en-gb" in lower_stem:
                            lang = "en-GB"
                        elif "de_de" in lower_stem or "de-" in lower_stem:
                            lang = "de-DE"
                        elif "fr_fr" in lower_stem or "fr-" in lower_stem:
                            lang = "fr-FR"
                        elif "es_es" in lower_stem or "es-" in lower_stem:
                            lang = "es-ES"

                        gender = "male" if any(n in lower_stem for n in ["ryan", "male", "alan", "guy", "dmitri", "kareem", "thorsten"]) else "female"

                        voices.append(TTSVoice(
                            id=stem,
                            name=f"{stem} (Neural)",
                            language=lang,
                            gender=gender,
                            is_offline=True,
                            description=f"Local Piper ONNX Model: {stem}"
                        ))
                        known_ids.add(stem.lower())
            except Exception as e:
                logger.warning(f"Failed scanning Piper voices directory: {e}")

        self._cached_voices = voices
        return voices

    def synthesize_to_wav(self, text: str, output_wav_path: str, config: SynthesisConfig) -> str:
        """Synthesize text to WAV file using Piper offline neural TTS."""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Input text cannot be empty.")

        os.makedirs(os.path.dirname(os.path.abspath(output_wav_path)), exist_ok=True)

        voice = config.voice or "en_US-ryan-medium"
        if voice.endswith(".onnx"):
            voice = voice[:-5]

        # Calculate speed factor
        speed = 1.0
        if config.rate_percentage:
            try:
                cleaned = config.rate_percentage.strip().rstrip('%')
                offset = float(cleaned) / 100.0
                speed = max(0.2, min(3.0, 1.0 + offset))
            except ValueError:
                pass
        elif config.rate and config.rate != 175:
            # Map standard 175 WPM to 1.0 multiplier
            speed = max(0.2, min(3.0, config.rate / 175.0))

        # Volume
        volume = 1.0
        if config.volume is not None:
            volume = max(0.0, min(2.0, float(config.volume)))

        target_wav = output_wav_path
        if not target_wav.lower().endswith(".wav"):
            target_wav = output_wav_path + ".wav"

        # Prepare execution
        cmd = [
            self.python_path,
            self.runner_path,
            "--voice", voice,
            "-o", target_wav,
            "--format", "wav",
            "--speed", f"{speed:.2f}",
            "--volume", f"{volume:.2f}"
        ]

        # For long text or multi-line text, pass via temporary text file to prevent CLI overflow
        temp_input_file = None
        if len(clean_text) > 800 or "\n" in clean_text:
            fd, temp_input_file = tempfile.mkstemp(suffix=".txt", prefix="piper_in_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(clean_text)
            cmd.extend(["-i", temp_input_file])
        else:
            cmd.extend(["-t", clean_text])

        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False
            )

            if not os.path.exists(target_wav) or os.path.getsize(target_wav) == 0:
                err_msg = (result.stderr or result.stdout or f"Process returned exit code {result.returncode}").strip()
                logger.error(f"Piper TTS synthesis failed: {err_msg}")
                raise RuntimeError(f"Piper TTS failed to generate WAV file ({target_wav}): {err_msg}")

            if target_wav != output_wav_path:
                import shutil
                shutil.move(target_wav, output_wav_path)

            return output_wav_path
        finally:
            if temp_input_file and os.path.exists(temp_input_file):
                try:
                    os.remove(temp_input_file)
                except OSError:
                    pass
