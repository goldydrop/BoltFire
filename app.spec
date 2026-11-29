# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

webview_datas, webview_binaries, webview_hiddenimports = collect_all('webview')
pystray_datas, pystray_binaries, pystray_hiddenimports = collect_all('pystray')
pil_datas, pil_binaries, pil_hiddenimports = collect_all('PIL')

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=webview_binaries + pystray_binaries + pil_binaries,
    datas=[
        ('index.html', '.'), 
        ('style.css', '.'), 
        ('script.js', '.'), 
        ('boltfire logo_main.svg', '.'),
        ('boltfire logo_main.ico', '.')
    ] + webview_datas + pystray_datas + pil_datas,
    hiddenimports=webview_hiddenimports + pystray_hiddenimports + pil_hiddenimports + ['clr', 'pythonnet'],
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
    name='app',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    icon='boltfire logo_main.ico',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
)
