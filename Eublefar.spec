# Eublefar.spec
import os
import sys
from PyInstaller.utils.hooks import collect_all

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

ICON = None
if IS_WIN and os.path.exists("icon.ico"):
    ICON = "icon.ico"
if IS_MAC and os.path.exists("icon.icns"):
    ICON = "icon.icns"

binaries, datas, hiddenimports = [], [("sprites", "sprites")], []
pkgs = ["pynput"]
if IS_MAC:
    pkgs += ["objc", "AppKit", "Foundation", "Quartz"]
for pkg in pkgs:
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h + [pkg]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "PIL"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Eublefar",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Eublefar",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="Eublefar.app",
        icon=ICON,
        bundle_identifier="com.urijbalasov.eublefar",
        info_plist={
            "CFBundleName": "Eublefar",
            "CFBundleDisplayName": "Eublefar",
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )