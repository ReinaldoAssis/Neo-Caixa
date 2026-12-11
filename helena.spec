# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

sys.path.insert(0, str(Path('.').resolve()))
try:
    from app.version import __version__ as APP_VERSION
except Exception:
    APP_VERSION = '0.1.0'

block_cipher = None

hiddenimports = [
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'reportlab.graphics.barcode',
    'xlrd',
    'openpyxl',
    'certifi',
]
hiddenimports += collect_submodules('app.modules')

if sys.platform == 'win32':
    hiddenimports += ['webview.platforms.edgechromium', 'webview.platforms.winforms', 'clr']
elif sys.platform == 'darwin':
    hiddenimports += ['webview.platforms.cocoa']
else:
    hiddenimports += ['webview.platforms.gtk', 'webview.platforms.qt']

a = Analysis(
    ['app/main.py'],
    pathex=[str(Path('.').resolve())],
    binaries=[],
    datas=[
        ('app/frontend/dist', 'frontend/dist'),
        ('app/assets/icon.ico', 'assets'),
        ('app/modules/conciliador/relatorio/assets', 'app/modules/conciliador/relatorio/assets'),
    ] + collect_data_files('certifi'),
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'matplotlib',
        'numpy',
        'pandas',
    ],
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
    name='NeoCaixa',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(Path('app/assets/icon.ico')) if Path('app/assets/icon.ico').exists() else None,
)

if sys.platform == 'darwin':
    app = BUNDLE(
        exe,
        name='NeoCaixa.app',
        icon=None,
        bundle_identifier='com.neocaixa.app',
        info_plist={
            'CFBundleName': 'Neo Caixa',
            'CFBundleDisplayName': 'Neo Caixa',
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'NSHighResolutionCapable': True,
        },
    )
