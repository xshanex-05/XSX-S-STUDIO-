# XSX Studio Desktop

Native desktop editor (Tkinter view + headless controller): project
home with nine templates (blank/motion-graphics/rigged/frame-by-frame
2D, blank/character/mechanical/creature 3D, hybrid), 2D shape/text/
layer editing, contextual editable properties, graphical timeline +
graph editor with draggable keyframes and interpolation choices,
undo/redo that persists across save/reopen, code editor, render
queue, Blender bridge.

Production panels (Nodes, Draw, Timeline Pro, Audio, Comp, Assets,
QC, Character, Sim) edit the active project's canonical data
through the controller (`xsx_desktop/integration.py`): node graph
create/connect/params/evaluate, cel drawing with immediate real
composite display, TimelinePro tracks/keys/clips (tracks named
`<element_id>.x|y|opacity` drive the viewport), audio workspace
synced to project audio with WAV mixdown, comp stack render/export,
asset library import/search/tags/thumbnails/relink, DirectorQC on
real project frames, character template add + rig validation, and
sim requests with honest backend capability labels. Long operations
run in background threads with progress and cancel. The status bar
shows unsaved state, path, missing assets and project errors;
shortcuts include Ctrl+S / Ctrl+Shift+S / Ctrl+O / Ctrl+Z / Ctrl+Y,
Space play-pause, Left/Right frame step, Home/End.

## Install (Windows, no admin)

Extract the zip fully, then run:

```powershell
powershell -ExecutionPolicy Bypass -File platform\desktop\install.ps1
```

- Copies the whole package (`xsx`, `studio_addon`, `animation`,
  `platform\sync`, `platform\desktop`) into
  `%LOCALAPPDATA%\Programs\XSXStudio`, preserving layout, and writes
  a quoted-path `XSX-Studio.cmd` launcher there.
- User data lives separately in `%LOCALAPPDATA%\XSXStudio`.
  `repair.ps1` re-copies program files and removes stale ones;
  `uninstall.ps1` removes only manifest-listed program files.
  Neither touches user data (`uninstall.ps1 -PurgeData` deletes it).
- Requires Python 3.10+ with Tkinter (detected via `py`/`python`/
  `XSX_PYTHON`). Pillow is checked and installed with
  `pip install --user "Pillow>=10.1,<11"` when missing
  (`-SkipDeps` to skip; PNG render/export needs it).
- Blender 5.2 is an optional external 3D backend, detected via
  `XSX_BLENDER`, PATH, or `Program Files\Blender Foundation`.
  It is not bundled. ffmpeg is optional for mp4 export.

The install logic lives in `xsx_desktop/installer.py` (stdlib only)
and is covered by clean-install simulation tests in a temp directory
with spaces in the path.

## Build the zip

```sh
python platform/desktop/build_package.py   # dist/XSX-Studio-<ver>-windows.zip + .sha256
```

## Build an executable (PyInstaller)

```sh
python platform/desktop/build_exe.py --check   # honest readiness report
python platform/desktop/build_exe.py           # build for THIS OS
```

PyInstaller cannot cross-compile: run it on Windows to get
`XSX-Studio.exe`. The bundle includes Python/Tkinter/Pillow and the
XSX packages, not Blender or ffmpeg.

## Develop

```sh
PYTHONPATH=.:platform/desktop python -m xsx_desktop.app
python -m unittest tests.test_xsx_desktop tests.test_desktop_packaging tests.test_desktop_editor
```

Known limits: the viewport draws 2D elements unrotated (rotation is
in the data and in PNG/SVG export paths); 3D viewport is an
orthographic node/bone preview, with real 3D rendering via Blender.
