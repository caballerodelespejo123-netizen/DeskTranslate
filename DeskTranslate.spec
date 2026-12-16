# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building DeskTranslate.exe on Windows 11."""

from pathlib import Path

project_root = Path(SPECPATH)

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[
        (str(project_root / "assets"), "assets"),
    ],
    hiddenimports=[
        "PyQt5.sip",
        "desk_translate.translators.google",
        "desk_translate.translators.bing",
        "desk_translate.translators.mymemory",
        "desk_translate.translators.llm",
        "desk_translate.translators.dictionary",
        "desk_translate.translators.wiktionary",
        "desk_translate.translators.youdao_dict",
        "desk_translate.translators.phonetics_local",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "scipy"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="DeskTranslate",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "assets" / "icon.ico"),
)
