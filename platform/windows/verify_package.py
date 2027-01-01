#!/usr/bin/env python3
"""Verify XSX Studio Windows/add-on packages on any OS (no Windows needed).

Checks: zip sidecar SHA-256, single package root, VERSION match,
SHA256SUMS coverage+hashes, required files, install.ps1 self-copy
guard, NSIS exit-code handling + LogicLib include, add-on zip and
extension zip contain every studio_addon module (incl.
simulation_ops) and the extension manifest version matches.
Exit 0 = all pass; prints one line per check.
"""
from __future__ import annotations
import argparse, hashlib, re, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    ap.add_argument("--version", default="0.1.0")
    a = ap.parse_args(); dist = Path(a.dist); fails = []
    def check(name, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip())
        if not ok: fails.append(name)
    win = dist / f"XSX-Studio-{a.version}-windows.zip"
    data = win.read_bytes()
    side = Path(str(win) + ".sha256")
    check("windows zip exists", win.is_file(), str(win))
    check("sidecar sha256", side.is_file() and side.read_text().split()[0] == sha(data), sha(data))
    z = zipfile.ZipFile(win); names = z.namelist()
    roots = {n.split("/")[0] for n in names}
    check("single root", roots == {f"XSX-Studio-{a.version}"}, str(roots))
    pre = f"XSX-Studio-{a.version}/"
    rel = {n[len(pre):]: z.read(n) for n in names if n.startswith(pre)}
    check("VERSION", rel.get("VERSION", b"").decode().strip() == a.version)
    sums = {}
    for line in rel.get("SHA256SUMS", b"").decode().splitlines():
        if line.strip():
            h, p = line.split(None, 1); sums[p.strip().lstrip("*")] = h
    check("SHA256SUMS coverage", set(sums) == set(rel) - {"SHA256SUMS"},
          f"{len(sums)}/{len(rel)-1}")
    bad = [p for p, h in sums.items() if sha(rel[p]) != h]
    check("SHA256SUMS hashes", not bad, ",".join(bad[:5]))
    for req in ("install.ps1","uninstall.ps1","xsx-studio.nsi",
                "xsx_studio/__init__.py","xsx_studio/simulation_ops.py",
                "xsx/__init__.py","xsx/simulation.py",
                "xsx/solver.py","xsx/audio_analysis.py",
                "platform/sync/xsx_sync/server.py"):
        check(f"required {req}", req in rel)
    inst = rel.get("install.ps1", b"").decode(errors="replace")
    check("install.ps1 self-copy guard", "GetFullPath" in inst and "$SrcFull -ne $DestFull" in inst)
    nsi = rel.get("xsx-studio.nsi", b"").decode(errors="replace")
    check("NSIS LogicLib", 'LogicLib.nsh' in nsi)
    check("NSIS exit codes checked", nsi.count("ExecWait") == nsi.count("' $0") and "${If} $0 != 0" in nsi)
    # add-on + extension zips vs source modules
    src_mods = sorted(p.name for p in (ROOT/"studio_addon"/"xsx_studio").glob("*.py"))
    for label, zp, prefix in (("addon", dist/f"xsx_studio-{a.version}.zip", "xsx_studio/"),
                              ("extension", dist/f"xsx_studio-{a.version}-extension.zip", "")):
        if not zp.is_file():
            check(f"{label} zip exists", False, str(zp)); continue
        zn = zipfile.ZipFile(zp).namelist()
        missing = [m for m in src_mods if prefix+m not in zn]
        check(f"{label} zip modules", not missing, ",".join(missing))
    ext = dist/f"xsx_studio-{a.version}-extension.zip"
    if ext.is_file():
        man = zipfile.ZipFile(ext).read("blender_manifest.toml").decode()
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', man)
        check("extension manifest version", bool(m) and m.group(1) == a.version,
              m.group(1) if m else "none")
    print("RESULT", "FAIL "+",".join(fails) if fails else "ALL PASS")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
