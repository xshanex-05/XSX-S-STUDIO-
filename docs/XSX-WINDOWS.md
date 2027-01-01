# XSX Studio Windows package

Build (any OS): `python3 platform/windows/build_windows_package.py`
then `python3 scripts/build_addon_zip.py`, verify on Linux with
`python3 platform/windows/verify_package.py` (sidecar SHA-256,
SHA256SUMS coverage/hashes, required modules incl.
`simulation_ops.py`/`xsx/simulation.py`, install.ps1 self-copy
guard, NSIS LogicLib + exit-code checks, add-on/extension module
completeness, manifest version). 2027-01-01: ALL PASS;
`dist/XSX-Studio-0.1.0-windows.zip` 153,554 bytes,
SHA-256 `d57a0e2477d80309ea300ffbbd6722572a7713b7c06b1749950d0131c3222716`.

Fixes 2027-01-01: `install.ps1` no longer copies payload onto
itself in the NSIS flow (source==destination guard); NSIS
`ExecWait` exit codes are checked (install failure aborts with a
message instead of silently continuing).

Honest limits: Windows install/launch still NOT TESTED (no Windows
in this VM, no pwsh, no makensis). GUI screenshot evidence also
blocked here: Blender 5.2 under Xvfb enables the add-on
(`ADDON_ENABLED`) but `bpy.ops.screen.screenshot` returns a black
1600x1000 frame (no GPU/EGL; extrema 0,0), and Blender 4.2.9
aborts with `Couldn't open libEGL.so.1`. The black frame was
deleted rather than presented as evidence. Real GUI evidence needs
a Windows/owner machine or a GL-capable host.
