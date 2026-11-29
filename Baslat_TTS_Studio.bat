@echo off
chcp 65001 > nul
title 🎙️ TTS Audio Studio & Whisper
cd /d "%~dp0"

echo ======================================================================
echo    🎙️ LOCAL TTS AUDIO STUDIO VE WHISPER AI BAŞLATILIYOR...
echo ======================================================================

if exist "%~dp0dist\TTS_Studio\TTS_Studio.exe" (
    echo [OK] Derlenmis EXE bulundu, masaüstü uygulamasi baslatiliyor...
    start "" "%~dp0dist\TTS_Studio\TTS_Studio.exe"
    exit /b
)

echo [OK] Python ortamı üzerinden masaüstü uygulaması baslatiliyor...
start "" pythonw app_gui.py
if errorlevel 1 (
    echo Pythonw baslatilamadi, standart python ile deneniyor...
    python app_gui.py
)
exit /b

