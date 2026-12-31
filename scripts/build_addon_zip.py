#!/usr/bin/env python3
"""Build installable XSX Studio add-on ZIPs.

Two formats, same code:
  dist/xsx_studio-<version>.zip            legacy add-on (folder at root),
                                           Preferences > Add-ons > Install
  dist/xsx_studio-<version>-extension.zip  Blender 4.2+ extension
                                           (manifest + files at root),
                                           Preferences > Get Extensions >
                                           Install from Disk

Usage: python3 scripts/build_addon_zip.py [--out DIR]
"""
import argparse
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "studio_addon", "xsx_studio")
VERSION = "0.1.0"

MANIFEST = """schema_version = "1.0.0"
id = "xsx_studio"
version = "%s"
name = "XSX Studio"
tagline = "General-purpose animation studio workspace"
maintainer = "xshanex"
type = "add-on"
blender_version_min = "4.2.0"
license = ["SPDX:MIT"]

[permissions]
files = "Save projects, render frames and export video"
""" % VERSION


def package_files():
    for dirpath, dirnames, filenames in os.walk(PACKAGE):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for filename in sorted(filenames):
            if filename.endswith((".py", ".toml", ".md")):
                yield os.path.join(dirpath, filename)


def build(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    legacy = os.path.join(out_dir, "xsx_studio-%s.zip" % VERSION)
    extension = os.path.join(out_dir, "xsx_studio-%s-extension.zip" % VERSION)
    files = list(package_files())
    if not files:
        raise SystemExit("no package files under %s" % PACKAGE)
    with zipfile.ZipFile(legacy, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, os.path.join(
                "xsx_studio", os.path.relpath(path, PACKAGE)))
    with zipfile.ZipFile(extension, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("blender_manifest.toml", MANIFEST)
        for path in files:
            archive.write(path, os.path.relpath(path, PACKAGE))
    for path in (legacy, extension):
        print("%s  %d bytes" % (path, os.path.getsize(path)))
    return legacy, extension


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"))
    build(parser.parse_args().out)
