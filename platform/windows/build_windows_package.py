#!/usr/bin/env python3
"""Build the reproducible XSX Studio Windows package (zip).

Layout inside ``XSX-Studio-<version>-windows.zip``::

    XSX-Studio-<version>/
      xsx_studio/          Blender add-on (studio_addon/xsx_studio)
      xsx/                 pure-Python core
      platform/sync/xsx_sync/  stdlib sync server (PYTHONPATH=platform/sync
                           python -m xsx_sync; 'platform' alone would
                           shadow the stdlib module of that name)
      install.ps1  uninstall.ps1
      launch-sync-server.ps1 / .bat   start-xsx-studio.bat
      xsx-studio.nsi       NSIS installer source (always included)
      README-WINDOWS.md  VERSION  SHA256SUMS

Reproducible: entries sorted, fixed zip timestamps/permissions, so
the same inputs produce a byte-identical zip (verified in tests).
A ``.sha256`` sidecar is written next to the zip.  With ``--nsis``
and ``makensis`` on PATH the NSIS installer .exe is also built;
without makensis the .nsi source still ships (stated honestly --
this build VM has no makensis and no Windows, so Windows launch is
NOT TESTED here; structure + checksums are verified on Linux).

Usage:
    python3 platform/windows/build_windows_package.py [--out dist]
        [--version 0.1.0] [--nsis]
    python3 platform/windows/build_windows_package.py \
        --verify dist/XSX-Studio-0.1.0-windows.zip
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = Path(__file__).resolve().parent / "templates"
PINNED_VERSION = "0.1.0"  # matches studio_addon bl_info version
_FIXED_DATE = (1980, 1, 1, 0, 0, 0)
_REQUIRED = ("install.ps1", "uninstall.ps1", "launch-sync-server.ps1",
             "launch-sync-server.bat", "start-xsx-studio.bat",
             "xsx-studio.nsi", "README-WINDOWS.md", "VERSION",
             "SHA256SUMS", "xsx_studio/__init__.py", "xsx/__init__.py",
             "xsx/project.py", "platform/sync/xsx_sync/server.py",
             "platform/sync/xsx_sync/__main__.py", "platform/sync/xsx_sync/client.py")


def collect_files(version: str) -> dict[str, bytes]:
    """arcname (relative to package root) -> bytes.  Deterministic."""
    files: dict[str, bytes] = {}

    def add_tree(source: Path, prefix: str) -> None:
        if not source.is_dir():
            raise SystemExit(f"missing source tree: {source}")
        for path in sorted(source.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            arc = f"{prefix}/{path.relative_to(source).as_posix()}"
            files[arc] = path.read_bytes()

    add_tree(ROOT / "studio_addon" / "xsx_studio", "xsx_studio")
    add_tree(ROOT / "xsx", "xsx")
    add_tree(ROOT / "platform" / "sync", "platform/sync")
    for name in ("install.ps1", "uninstall.ps1", "launch-sync-server.ps1",
                 "launch-sync-server.bat", "start-xsx-studio.bat",
                 "xsx-studio.nsi", "README-WINDOWS.md"):
        path = TEMPLATES / name
        if not path.is_file():
            raise SystemExit(f"missing template: {path}")
        # Windows scripts get CRLF so cmd.exe/PowerShell are happy;
        # conversion is deterministic.
        text = path.read_bytes().replace(b"\r\n", b"\n")
        if name.endswith((".bat", ".ps1")):
            text = text.replace(b"\n", b"\r\n")
        files[name] = text
    files["VERSION"] = (version + "\n").encode()
    sums = "".join(
        f"{hashlib.sha256(files[arc]).hexdigest()}  {arc}\n"
        for arc in sorted(files))
    files["SHA256SUMS"] = sums.encode()
    return files


def build(out_dir: Path, version: str = PINNED_VERSION,
          nsis: bool = False) -> Path:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"version must be pinned semver, got {version!r}")
    files = collect_files(version)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"XSX-Studio-{version}-windows.zip"
    root_name = f"XSX-Studio-{version}"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for arc in sorted(files):
            info = zipfile.ZipInfo(f"{root_name}/{arc}", _FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3
            archive.writestr(info, files[arc])
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sidecar = zip_path.with_suffix(zip_path.suffix + ".sha256")
    sidecar.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    print(f"{zip_path}  {zip_path.stat().st_size} bytes")
    print(f"sha256 {digest}")
    verify(zip_path)
    if nsis:
        build_nsis(zip_path, version, out_dir)
    return zip_path


def verify(zip_path: Path) -> dict:
    """Structure + checksum verification (runs on Linux; this does
    NOT prove Windows launch, which needs a Windows machine)."""
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        roots = {n.split("/")[0] for n in names}
        if len(roots) != 1:
            raise SystemExit(f"package must have one root, got {roots}")
        root = roots.pop()
        rel = {n[len(root) + 1:]: archive.read(n) for n in names}
    missing = [r for r in _REQUIRED if r not in rel]
    if missing:
        raise SystemExit(f"package missing required files: {missing}")
    version = rel["VERSION"].decode().strip()
    if root != f"XSX-Studio-{version}":
        raise SystemExit("VERSION file does not match package root")
    checked = 0
    for line in rel["SHA256SUMS"].decode().splitlines():
        digest, arc = line.split("  ", 1)
        if arc not in rel:
            raise SystemExit(f"SHA256SUMS lists missing file {arc}")
        if hashlib.sha256(rel[arc]).hexdigest() != digest:
            raise SystemExit(f"checksum mismatch: {arc}")
        checked += 1
    if checked != len(rel) - 1:  # everything except SHA256SUMS itself
        raise SystemExit("SHA256SUMS does not cover every file")
    print(f"verify OK: {len(rel)} files, {checked} checksums, "
          f"version {version} (Windows launch NOT TESTED on Linux)")
    return {"files": len(rel), "checksums": checked, "version": version}


def build_nsis(zip_path: Path, version: str, out_dir: Path) -> Path:
    makensis = shutil.which("makensis")
    if not makensis:
        raise SystemExit(
            "makensis not found: NSIS source xsx-studio.nsi is inside "
            "the zip; build the .exe on a machine with NSIS installed")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(tmp)
        pkg = Path(tmp) / f"XSX-Studio-{version}"
        subprocess.run([makensis, f"-DXSX_VERSION={version}",
                        "xsx-studio.nsi"], cwd=pkg, check=True)
        exe = pkg / f"XSX-Studio-{version}-setup.exe"
        dest = out_dir / exe.name
        shutil.copyfile(exe, dest)
        print(f"{dest}  {dest.stat().st_size} bytes")
        return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist"))
    parser.add_argument("--version", default=PINNED_VERSION)
    parser.add_argument("--nsis", action="store_true",
                        help="also build the NSIS .exe (needs makensis)")
    parser.add_argument("--verify", metavar="ZIP",
                        help="verify an existing package and exit")
    args = parser.parse_args(argv)
    if args.verify:
        verify(Path(args.verify))
    else:
        build(Path(args.out), args.version, nsis=args.nsis)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
