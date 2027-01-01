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
import importlib.util
import json
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = HERE / "xsx-studio.spec"


def readiness():
    checks = {
        "platform": platform.system(),
        "python": sys.version.split()[0],
        "pyinstaller": importlib.util.find_spec("PyInstaller")
        is not None,
        "pillow": importlib.util.find_spec("PIL") is not None,
        "tkinter": importlib.util.find_spec("tkinter") is not None,
        "spec": str(SPEC),
        "spec_exists": SPEC.is_file(),
    }
    problems = []
    if not checks["pyinstaller"]:
        problems.append(
            "PyInstaller is not installed in this Python. Install it "
            "with: python -m pip install pyinstaller "
            "(build-time only, not shipped).")
    if not checks["pillow"]:
        problems.append("Pillow missing: python -m pip install "
                        "\"Pillow>=10.1,<11\"")
    if not checks["tkinter"]:
        problems.append("Tkinter missing from this Python; use a "
                        "python.org build with Tcl/Tk.")
    if checks["platform"] != "Windows":
        problems.append(
            f"Running on {checks['platform']}: PyInstaller cannot "
            "cross-compile, so this build would produce a "
            f"{checks['platform']} binary, NOT XSX-Studio.exe. "
            "Run on Windows for the Windows executable.")
    checks["problems"] = problems
    checks["can_build_here"] = checks["pyinstaller"] and \
        checks["pillow"] and checks["tkinter"] and checks["spec_exists"]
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
    result = subprocess.run(cmd, capture_output=True, text=True)
    exe_name = "XSX-Studio.exe" if platform.system() == "Windows" \
        else "XSX-Studio"
    exe = dist / "XSX-Studio" / exe_name
    if result.returncode != 0 or not exe.is_file():
        return {"ok": False, **state,
                "error": "PyInstaller failed or output missing",
                "stdout": result.stdout[-3000:],
                "stderr": result.stderr[-3000:],
                "expected": str(exe)}
    return {"ok": True, **state, "executable": str(exe),
            "size": exe.stat().st_size,
            "sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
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
