# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

docx_datas = collect_data_files('docx')
docx_hidden = collect_submodules('docx')

a = Analysis(
    ['app_gui.py'],
    pathex=[],
    binaries=[],
    datas=[('web', 'web'), ('presets', 'presets'), ('tts_engine', 'tts_engine')] + docx_datas,
    hiddenimports=[
        'web_server',
        'pyttsx3.drivers',
        'pyttsx3.drivers.sapi5',
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
        'clr',
        'pythonnet',
        'win32com',
        'win32com.client',
        'docx'
    ] + docx_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TTS_Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TTS_Studio',
)
