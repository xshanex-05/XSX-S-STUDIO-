"""Build the XSX Studio desktop zip (deterministic, hash-manifested).

The zip preserves repo layout so install.ps1 / installer.py can copy
every tree (xsx, studio_addon, animation, platform/sync,
platform/desktop) into a per-user install directory.  A
PACKAGE-MANIFEST.json with per-file sha256 is embedded, and a
.zip.sha256 sidecar is written next to the archive.

Reproducibility: entry order, timestamps, permissions, creator OS
and compression level are all pinned, so the same source tree
produces a byte-identical zip (and sha256) on Windows and Linux.
Credential-looking files inside a package tree abort the build
instead of being silently shipped or silently dropped.

Usage:
  python platform/desktop/build_package.py [--out PATH]
  python platform/desktop/build_package.py --verify PATH.zip
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xsx_desktop.installer import (  # noqa: E402
    PACKAGE_TREES, VERSION, is_secret_path, package_files)

_FIXED_DATE = (2024, 1, 1, 0, 0, 0)  # reproducible archives


def _zip_info(rel):
    info = zipfile.ZipInfo(rel, date_time=_FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    # Pin creator OS + permissions: ZipInfo defaults differ between
    # Windows (create_system=0) and POSIX (3), which alone changes
    # the archive hash for identical contents.
    info.create_system = 3
    info.external_attr = 0o644 << 16
    return info


def _secret_files(root):
    found = []
    for tree in PACKAGE_TREES:
        base = Path(root) / tree
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and is_secret_path(
                    path.relative_to(root).as_posix()):
                found.append(path.relative_to(root).as_posix())
    return found


def build_package(root, out=None):
    root = Path(root).resolve()
    out = Path(out) if out else \
        root / "dist" / f"XSX-Studio-{VERSION}-windows.zip"
    secrets = _secret_files(root)
    if secrets:
        raise SystemExit(
            "refusing to package credential-looking files: "
            + ", ".join(secrets)
            + " (remove them from the package trees first)")
    files = package_files(root)  # raises if a tree is missing
    if out.resolve() in {p.resolve() for p in files.values()}:
        raise SystemExit(f"output {out} would overwrite a package file")
    hashes = {}
    for rel, path in sorted(files.items()):
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"format": "xsx-studio-package", "version": VERSION,
                "files": hashes}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".tmp{os.getpid()}")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for rel, path in sorted(files.items()):
            archive.writestr(_zip_info(rel), path.read_bytes())
        archive.writestr(
            _zip_info("PACKAGE-MANIFEST.json"),
            json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, out)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    sidecar = out.with_name(out.name + ".sha256")
    sidecar_tmp = sidecar.with_name(sidecar.name + f".tmp{os.getpid()}")
    sidecar_tmp.write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    os.replace(sidecar_tmp, sidecar)
    check = verify_package(out)
    if not check["ok"]:
        raise SystemExit(f"built package failed verification: {check}")
    return {"path": str(out), "size": out.stat().st_size,
            "sha256": digest, "files": len(files),
            "sidecar": str(sidecar), "verified": True}


def verify_package(path):
    """Prove a built zip matches its embedded manifest and sidecar.

    Checks: no duplicate/traversal/secret entries, every manifest
    file present with matching sha256, no unlisted files, and the
    .sha256 sidecar (when present) matches the archive bytes."""
    path = Path(path)
    problems = []
    if not path.is_file():
        return {"ok": False, "problems": [f"{path} does not exist"]}
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    if sidecar.is_file():
        recorded = sidecar.read_text(encoding="utf-8").split()
        if not recorded or recorded[0] != digest:
            problems.append("sidecar sha256 does not match archive")
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        return {"ok": False, "sha256": digest,
                "problems": [f"not a zip file: {exc}"]}
    with archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            problems.append("duplicate entries in archive")
        for name in names:
            if name.startswith("/") or ".." in Path(name).parts:
                problems.append(f"unsafe entry {name!r}")
            if is_secret_path(name):
                problems.append(f"credential-looking entry {name!r}")
        if "PACKAGE-MANIFEST.json" not in names:
            problems.append("PACKAGE-MANIFEST.json missing")
            return {"ok": False, "sha256": digest,
                    "problems": problems}
        try:
            manifest = json.loads(
                archive.read("PACKAGE-MANIFEST.json"))
            listed = manifest["files"]
        except Exception as exc:
            return {"ok": False, "sha256": digest,
                    "problems": problems + [f"bad manifest: {exc}"]}
        for rel, expected in sorted(listed.items()):
            if rel not in names:
                problems.append(f"manifest file missing: {rel}")
            elif hashlib.sha256(archive.read(rel)).hexdigest() \
                    != expected:
                problems.append(f"hash mismatch: {rel}")
        for name in sorted(set(names) - set(listed)
                           - {"PACKAGE-MANIFEST.json"}):
            problems.append(f"unlisted file in archive: {name}")
    return {"ok": not problems, "sha256": digest,
            "files": len(listed), "version": manifest.get("version"),
            "problems": problems}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="build_package")
    parser.add_argument("--root", default=str(
        Path(__file__).resolve().parents[2]))
    parser.add_argument("--out", default=None)
    parser.add_argument("--verify", default=None,
                        help="verify an existing zip and exit")
    args = parser.parse_args(argv)
    if args.verify:
        result = verify_package(args.verify)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    result = build_package(args.root, args.out)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
