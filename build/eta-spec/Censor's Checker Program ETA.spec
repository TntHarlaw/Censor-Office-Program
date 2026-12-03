# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['../../App Files/main_menu.py'],
    pathex=['Checker Programs'],
    binaries=[],
    datas=[],
    hiddenimports=['Gens', 'Colleges', 'Roster_Comparison', 'Directorate_Groups'],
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
    a.binaries,
    a.datas,
    [],
    name="Censor's Checker Program ETA",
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
)
