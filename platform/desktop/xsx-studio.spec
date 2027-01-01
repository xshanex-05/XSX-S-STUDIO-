# PyInstaller spec for XSX Studio desktop.
#
# Honest scope: this bundles Python + Tkinter + Pillow + the XSX
# packages into a windowed executable. It does NOT bundle Blender
# (optional external 3D backend, detected at runtime) or ffmpeg.
# PyInstaller cannot cross-compile: run build_exe.py ON Windows to
# get XSX-Studio.exe; running it on Linux/macOS produces a binary
# for that OS only.
import os
import sys

SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))
ROOT = os.path.dirname(os.path.dirname(SPEC_DIR))

# Data trees kept in repo layout so runtime path logic (installer,
# addon/sync discovery) sees the same structure as the zip install.
datas = []
for tree in ("xsx", "studio_addon", "animation",
              os.path.join("platform", "sync"),
              os.path.join("platform", "desktop")):
    datas.append((os.path.join(ROOT, tree), tree))
datas.append((os.path.join(ROOT, "requirements.txt"), "."))

hiddenimports = [
    "xsx", "xsx_desktop", "xsx_desktop.app", "xsx_desktop.controller",
    "xsx_desktop.templates", "xsx_desktop.installer",
    "animation.clip_engine", "animation.curves",
    "animation.stop_motion", "animation.facial", "animation.ik",
    "animation.hand_system", "animation.head_motion",
    "PIL", "PIL.Image", "PIL.ImageDraw",
]

a = Analysis(
    [os.path.join(SPEC_DIR, "xsx_studio_main.py")],
    pathex=[ROOT, SPEC_DIR, os.path.join(ROOT, "platform", "sync")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["bpy"],  # Blender addon loads inside Blender only
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="XSX-Studio",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # windowed app; use build_exe.py --console to debug
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="XSX-Studio",
)
