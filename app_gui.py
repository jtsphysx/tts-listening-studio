#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Desktop App GUI for Local & Offline TTS Studio.
Runs the internal HTTP server in background and opens a native desktop window.
"""

import os
import sys
import logging
import threading
import time
import socket
import webbrowser
from pathlib import Path
from http.server import HTTPServer

# Fix base path when running as PyInstaller bundled executable
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).parent.resolve()

os.chdir(str(BASE_DIR))

# Ensure UTF-8 on Windows and avoid NoneType stream errors
if sys.platform == "win32":
    try:
        if sys.stdout:
            sys.stdout.reconfigure(encoding='utf-8')
        if sys.stderr:
            sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

log_file = BASE_DIR / "tts_studio.log"
logging.basicConfig(
    filename=str(log_file),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("tts_gui")

import web_server
from web_server import TTSStudioRequestHandler


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


def find_free_port(start_port=8080):
    for p in range(start_port, start_port + 50):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('127.0.0.1', p))
                return p
        except OSError:
            continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start_server_thread(port):
    try:
        server = ReusableHTTPServer(('127.0.0.1', port), TTSStudioRequestHandler)
        logger.info(f"Server started on http://127.0.0.1:{port}/")
        server.serve_forever()
    except Exception as e:
        logger.exception(f"Failed to start HTTP server on port {port}: {e}")


def main():
    port = find_free_port(8080)
    logger.info(f"Selected port: {port}")
    server_thread = threading.Thread(target=start_server_thread, args=(port,), daemon=True)
    server_thread.start()

    # Wait until server accepts connections (up to 2 seconds)
    for _ in range(20):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(('127.0.0.1', port)) == 0:
                    break
        except Exception:
            pass
        time.sleep(0.1)

    target_url = f"http://127.0.0.1:{port}/"

    # 1. Try launching native desktop window with pywebview
    try:
        import webview
        window = webview.create_window(
            title="🎙️ Local TTS Audio Studio & Whisper STT",
            url=target_url,
            width=1280,
            height=860,
            min_size=(960, 620),
            resizable=True
        )
        logger.info("Starting webview GUI window...")
        webview.start()
        sys.exit(0)
    except Exception as e:
        logger.warning(f"pywebview GUI fallback to browser: {e}")
        if sys.stdout:
            print(f"pywebview GUI fallback to browser: {e}")

    # 2. Fallback: Open system default browser
    webbrowser.open(target_url)
    msg = f"🎙️ Local TTS Studio Açıldı: {target_url}\nKapatmak için pencereyi kapatabilir veya Ctrl+C yapabilirsiniz."
    logger.info(msg)
    if sys.stdout:
        print("=" * 65)
        print(msg)
        print("=" * 65)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        if sys.stdout:
            print("\nKapatılıyor...")


if __name__ == "__main__":
    main()
