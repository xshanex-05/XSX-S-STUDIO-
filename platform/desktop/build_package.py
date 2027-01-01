"""Build the XSX Studio desktop zip (deterministic, hash-manifested).

The zip preserves repo layout so install.ps1 / installer.py can copy
every tree (xsx, studio_addon, animation, platform/sync,
platform/desktop) into a per-user install directory.  A
PACKAGE-MANIFEST.json with per-file sha256 is embedded, and a
.zip.sha256 sidecar is written next to the archive.

Usage: python platform/desktop/build_package.py [--out PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xsx_desktop.installer import VERSION, package_files  # noqa: E402

_FIXED_DATE = (2024, 1, 1, 0, 0, 0)  # reproducible archives


def build_package(root, out=None):
    root = Path(root).resolve()
    out = Path(out) if out else \
        root / "dist" / f"XSX-Studio-{VERSION}-windows.zip"
    files = package_files(root)  # raises if a tree is missing
    hashes = {}
    for rel, path in sorted(files.items()):
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"format": "xsx-studio-package", "version": VERSION,
                "files": hashes}
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for rel, path in sorted(files.items()):
            info = zipfile.ZipInfo(rel, date_time=_FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
        info = zipfile.ZipInfo("PACKAGE-MANIFEST.json",
                               date_time=_FIXED_DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, json.dumps(manifest, indent=2,
                                          sort_keys=True) + "\n")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    sidecar = out.with_name(out.name + ".sha256")
    sidecar.write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    return {"path": str(out), "size": out.stat().st_size,
            "sha256": digest, "files": len(files),
            "sidecar": str(sidecar)}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="build_package")
    parser.add_argument("--root", default=str(
        Path(__file__).resolve().parents[2]))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    result = build_package(args.root, args.out)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
