# -*- mode: python ; coding: utf-8 -*-
# Spec do PyInstaller (linha 6.x) para gerar um único .exe com Python embutido.
# Uso: pyinstaller JuntaPDF.spec
#
# Decisões deliberadas:
# - upx=False: UPX corrompe DLLs do Qt e é gatilho clássico de falso positivo
#   de antivírus — inaceitável para distribuição em empresa.
# - console=False: app gráfico; diagnóstico vai para o log em
#   %LOCALAPPDATA%/JuntaPDF/logs (ver app/main.py).

a = Analysis(
    ['run.py'],
    pathex=[],
    binaries=[],
    datas=[('icone.ico', '.')],
    hiddenimports=['reportlab.graphics.barcode', 'PySide6.QtPdf'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PySide6.QtWebEngineCore', 'PySide6.QtNetwork',
              'PySide6.Qt3DCore', 'PySide6.QtMultimedia'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='JuntaPDF',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icone.ico',
    version='version_info.txt',
)
