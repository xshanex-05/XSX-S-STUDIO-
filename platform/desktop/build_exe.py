"""Build the PyInstaller executable, honestly.

PyInstaller is not a cross-compiler and is not a runtime dependency:
this script reports exactly what is missing instead of pretending a
Windows .exe can be produced on Linux, and only claims success when
the expected output file exists afterwards.

Usage:
  python platform/desktop/build_exe.py --check   # readiness only
  python platform/desktop/build_exe.py           # build for THIS OS
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = HERE / "xsx-studio.spec"


def readiness():
    try:
        pillow_version = importlib.metadata.version("Pillow")
    except importlib.metadata.PackageNotFoundError:
        pillow_version = None
    pillow_ok = False
    if pillow_version:
        parts = tuple(int(p) for p in pillow_version.split(".")[:2]
                      if p.isdigit())
        pillow_ok = (10, 1) <= parts < (11, 0)
    try:
        import tkinter  # noqa: F401  (import, not just find_spec:
        tkinter_ok = True  # a broken Tcl install still has a spec)
    except Exception:
        tkinter_ok = False
    spec_text = SPEC.read_text(encoding="utf-8") if SPEC.is_file() \
        else ""
    checks = {
        "platform": platform.system(),
        "python": sys.version.split()[0],
        "python_ok": sys.version_info >= (3, 10),
        "pyinstaller": importlib.util.find_spec("PyInstaller")
        is not None,
        "pillow": pillow_version is not None,
        "pillow_version": pillow_version,
        "pillow_ok": pillow_ok,
        "tkinter": tkinter_ok,
        "spec": str(SPEC),
        "spec_exists": SPEC.is_file(),
        "spec_entrypoint": "xsx_studio_main.py" in spec_text
        and (HERE / "xsx_studio_main.py").is_file(),
    }
    problems = []
    if not checks["python_ok"]:
        problems.append(
            f"Python {checks['python']} is older than 3.10.")
    if not checks["pyinstaller"]:
        problems.append(
            "PyInstaller is not installed in this Python. Install it "
            "with: python -m pip install pyinstaller "
            "(build-time only, not shipped).")
    if not checks["pillow"]:
        problems.append("Pillow missing: python -m pip install "
                        "\"Pillow>=10.1,<11\"")
    elif not pillow_ok:
        problems.append(
            f"Pillow {pillow_version} is outside the tested range "
            ">=10.1,<11; the exe would bundle an unverified version.")
    if not checks["tkinter"]:
        problems.append("Tkinter missing/broken in this Python; use "
                        "a python.org build with Tcl/Tk.")
    if not checks["spec_entrypoint"]:
        problems.append(
            "xsx-studio.spec or its xsx_studio_main.py entrypoint "
            "is missing; restore platform/desktop from the package.")
    if checks["platform"] != "Windows":
        problems.append(
            f"Running on {checks['platform']}: PyInstaller cannot "
            "cross-compile, so this build would produce a "
            f"{checks['platform']} binary, NOT XSX-Studio.exe. "
            "Run on Windows for the Windows executable.")
    checks["problems"] = problems
    checks["can_build_here"] = checks["python_ok"] and \
        checks["pyinstaller"] and checks["pillow_ok"] and \
        checks["tkinter"] and checks["spec_exists"] and \
        checks["spec_entrypoint"]
    checks["produces_windows_exe"] = checks["can_build_here"] and \
        checks["platform"] == "Windows"
    return checks


def build(dist_dir=None, console=False):
    state = readiness()
    if not state["can_build_here"]:
        return {"ok": False, **state}
    dist = Path(dist_dir) if dist_dir else ROOT / "dist" / "pyinstaller"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm",
           "--clean", "--distpath", str(dist),
           "--workpath", str(dist / "build"), str(SPEC)]
    # Pinned build environment: identical source + toolchain should
    # produce an identical binary hash.
    env = dict(os.environ, SOURCE_DATE_EPOCH="1704067200",
               PYTHONHASHSEED="0")
    result = subprocess.run(cmd, capture_output=True, text=True,
                            env=env)
    exe_name = "XSX-Studio.exe" if platform.system() == "Windows" \
        else "XSX-Studio"
    exe = dist / "XSX-Studio" / exe_name
    if result.returncode != 0 or not exe.is_file():
        return {"ok": False, **state,
                "error": "PyInstaller failed or output missing",
                "stdout": result.stdout[-3000:],
                "stderr": result.stderr[-3000:],
                "expected": str(exe)}
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    sidecar = exe.with_name(exe.name + ".sha256")
    sidecar.write_text(f"{digest}  {exe.name}\n", encoding="utf-8")
    return {"ok": True, **state, "executable": str(exe),
            "size": exe.stat().st_size, "sha256": digest,
            "sidecar": str(sidecar),
            "note": "Blender/ffmpeg are external and not bundled."}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="build_exe")
    parser.add_argument("--check", action="store_true",
                        help="report readiness, build nothing")
    parser.add_argument("--dist", default=None)
    args = parser.parse_args(argv)
    result = readiness() if args.check else build(args.dist)
    print(json.dumps(result, indent=2))
    if args.check:
        return 0 if result["can_build_here"] else 1
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
