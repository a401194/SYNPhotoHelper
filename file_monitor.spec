# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_dynamic_libs

block_cipher = None

# Collect system libraries
binaries = []
lib_path = '/lib/x86_64-linux-gnu'
required_libs = [
    'libz.so.1',
    'libpq.so.5',
    'libcrypto.so.1.1',
    'libssl.so.1.1',
]

for lib in required_libs:
    lib_file = os.path.join(lib_path, lib)
    if os.path.exists(lib_file):
        binaries.append((lib_file, '.'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=[],
    hiddenimports=[
        'watchdog.observers.inotify',
        'watchdog.observers.fsevents',
        'watchdog.observers.polling',
        'psycopg2',
        'flask'
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='file_monitor',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir='.',
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
) 