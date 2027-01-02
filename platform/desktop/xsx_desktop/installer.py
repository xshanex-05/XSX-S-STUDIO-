"""XSX Studio desktop installer core (standard library only).

This module is deliberately importable and runnable on its own
(``python installer.py install ...``) because install.ps1 needs it
before anything is installed: it must not import ``xsx`` or any
third-party package.

Layout contract
---------------
A *package root* (the extracted zip, or a repo checkout) contains::

    xsx/  studio_addon/  animation/  requirements.txt
    platform/sync/  platform/desktop/

All of those trees are copied, preserving layout, into a per-user
(non-admin) install directory.  ``animation/`` is required at runtime:
``xsx.motion`` / ``xsx.rig`` import ``animation.clip_engine`` etc.
lazily, so an install without it imports fine and then crashes on
first sample -- exactly the failure this installer exists to prevent.

User data (recent list, settings, default project folder) lives in a
*separate* data directory.  Repair/reinstall only rewrites program
files listed in the install manifest; uninstall removes only those
files.  Neither touches the data directory unless ``purge_data`` is
explicitly requested, and unknown files inside the install directory
are preserved and reported, never silently deleted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.4.0"
MIN_PYTHON = (3, 10)
# Mirrors requirements.txt.  Pillow outside this range still runs the
# editor; it is reported as incompatible, not treated as missing.
PILLOW_SPEC = "Pillow>=10.1,<11"
PACKAGE_TREES = ("xsx", "studio_addon", "animation",
                 "platform/sync", "platform/desktop")
PACKAGE_FILES = ("requirements.txt",)
MANIFEST_NAME = ".xsx-install-manifest.json"
LAUNCHER_CMD = "XSX-Studio.cmd"
LAUNCHER_SH = "xsx-studio.sh"
_SKIP_DIRS = {"__pycache__", ".git"}
_SKIP_SUFFIXES = {".pyc", ".pyo"}
# Never ship credential material that happens to sit inside a
# package tree (a stray keystore/.env in a checkout must not end up
# in every user's install zip).
_SECRET_NAMES = {"local.properties", "credentials.json",
                 "id_rsa", "id_ed25519"}
_SECRET_SUFFIXES = {".keystore", ".jks", ".pem", ".key", ".p12",
                    ".pfx"}


def is_secret_path(rel):
    name = Path(rel).name.lower()
    return name in _SECRET_NAMES or name.startswith(".env") or \
        name.startswith("credentials") or \
        Path(name).suffix in _SECRET_SUFFIXES


class InstallError(RuntimeError):
    pass


# ------------------------------------------------------------------ paths
def find_package_root(start=None):
    """Walk up from ``start`` to the dir holding xsx/ + platform/desktop/."""
    here = Path(start or __file__).resolve()
    if here.is_file():
        here = here.parent
    for candidate in (here, *here.parents):
        if (candidate / "xsx" / "__init__.py").is_file() and \
                (candidate / "platform" / "desktop").is_dir():
            return candidate
    return None


def default_install_dir(env=None, platform=None):
    """Per-user install dir; never needs admin rights."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if platform.startswith("win"):
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Programs" / "XSXStudio"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "XSXStudio" / "program"


def default_data_dir(env=None, platform=None):
    """Per-user data dir, sibling of (never inside) the install dir."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if platform.startswith("win"):
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "XSXStudio"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "XSXStudio" / "data"


def _is_within(child, parent):
    try:
        Path(child).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def _guard_paths(source, dest, data_dir):
    source, dest, data_dir = Path(source), Path(dest), Path(data_dir)
    if dest.resolve() in (Path(dest.anchor), Path.home().resolve()):
        raise InstallError(f"refusing to install into {dest}")
    if _is_within(dest, source) or _is_within(source, dest):
        raise InstallError(
            "install directory and package source must not contain "
            f"each other (source={source}, dest={dest})")
    if _is_within(data_dir, dest) or _is_within(dest, data_dir):
        raise InstallError(
            "data directory must be separate from the install "
            f"directory so repair/uninstall can preserve it "
            f"(dest={dest}, data={data_dir})")


# -------------------------------------------------------------- detection
def _run(cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def parse_version(text):
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not match:
        return None
    return tuple(int(g or 0) for g in match.groups())


def probe_python(executable):
    """Report version / Tkinter / Pillow for one interpreter."""
    info = {"executable": str(executable), "found": False,
            "version": None, "ok": False, "tkinter": False,
            "pillow": None, "pillow_ok": False, "error": None}
    if not executable or not Path(executable).exists() and \
            not shutil.which(str(executable)):
        info["error"] = "not found"
        return info
    code = (
        "import json,sys\n"
        "out={'version':list(sys.version_info[:3])}\n"
        "try:\n import tkinter; out['tkinter']=True\n"
        "except Exception as e: out['tkinter']=False; out['tk_error']=str(e)\n"
        "try:\n import PIL; out['pillow']=PIL.__version__\n"
        "except Exception as e: out['pillow']=None; out['pil_error']=str(e)\n"
        "print(json.dumps(out))\n")
    try:
        result = _run([str(executable), "-c", code])
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except Exception as exc:  # broken interpreter, timeout, bad output
        info["error"] = f"probe failed: {exc}"
        return info
    info["found"] = True
    info["version"] = ".".join(str(v) for v in data["version"])
    info["ok"] = tuple(data["version"][:2]) >= MIN_PYTHON
    info["tkinter"] = bool(data.get("tkinter"))
    info["pillow"] = data.get("pillow")
    pillow = parse_version(info["pillow"] or "")
    info["pillow_ok"] = bool(pillow and (10, 1) <= pillow[:2] < (11, 0))
    if not info["ok"]:
        info["error"] = (f"Python {info['version']} is older than "
                         f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}")
    return info


def detect_python(candidates=None, env=None):
    """First usable interpreter: explicit, XSX_PYTHON, py launcher,
    pythonw/python/python3 on PATH, then the running interpreter."""
    env = os.environ if env is None else env
    tried = []
    names = list(candidates or [])
    if env.get("XSX_PYTHON"):
        names.append(env["XSX_PYTHON"])
    names += ["py", "python", "python3", sys.executable]
    seen = set()
    for name in names:
        if not name:
            continue
        exe = name if Path(name).exists() else shutil.which(str(name))
        if not exe or exe in seen:
            continue
        seen.add(exe)
        # The Windows py launcher needs -3 to pick Python 3.
        probe = probe_python(exe)
        if not probe["found"] and Path(exe).name.lower().startswith("py"):
            try:
                out = _run([exe, "-3", "-c",
                            "import sys;print(sys.executable)"])
                real = out.stdout.strip().splitlines()[-1]
                probe = probe_python(real)
            except Exception:
                pass
        tried.append(probe)
        if probe["ok"]:
            return {"selected": probe, "tried": tried}
    return {"selected": None, "tried": tried}


def detect_blender(env=None, which=shutil.which, glob_roots=None):
    """XSX_BLENDER, then PATH, then standard Windows install folders.
    Blender is an optional backend; absence is reported, not fatal."""
    env = os.environ if env is None else env
    candidates = []
    if env.get("XSX_BLENDER"):
        candidates.append(env["XSX_BLENDER"])
    on_path = which("blender")
    if on_path:
        candidates.append(on_path)
    roots = glob_roots
    if roots is None:
        roots = [Path(env.get("ProgramFiles", r"C:\Program Files")) /
                 "Blender Foundation"]
    for root in roots:
        try:
            candidates += [str(p) for p in sorted(
                Path(root).glob("Blender */blender.exe"), reverse=True)]
        except OSError:
            pass
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            version = None
            try:
                out = _run([candidate, "--version"], timeout=30)
                version = (out.stdout or "").strip().splitlines()[0] \
                    if out.stdout.strip() else None
            except Exception:
                version = None
            return {"available": True, "path": str(candidate),
                    "version": version}
    return {"available": False, "path": None, "version": None,
            "hint": "Install Blender 5.2 or set XSX_BLENDER to "
                    "blender.exe; the 2D editor works without it."}


def detect_ffmpeg(env=None, which=shutil.which):
    """ffmpeg + ffprobe (both required for MP4 export/validation).

    XSX_FFMPEG may point at the ffmpeg binary; ffprobe is then
    looked for beside it first.  Absence is a warning, not fatal:
    the editor and PNG sequence render work without it."""
    env = os.environ if env is None else env
    ffmpeg = env.get("XSX_FFMPEG") or which("ffmpeg")
    ffprobe = None
    if ffmpeg:
        sibling = Path(ffmpeg).with_name(
            "ffprobe.exe" if str(ffmpeg).lower().endswith(".exe")
            else "ffprobe")
        ffprobe = str(sibling) if sibling.exists() else which("ffprobe")
    else:
        ffprobe = which("ffprobe")
    versions = {}
    for name, path in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)):
        versions[name] = None
        if path and Path(path).exists():
            try:
                out = _run([path, "-version"], timeout=15)
                first = (out.stdout or "").strip().splitlines()
                versions[name] = first[0] if first else None
            except Exception:
                versions[name] = None
    available = bool(ffmpeg and ffprobe and Path(ffmpeg).exists()
                     and Path(ffprobe).exists())
    return {"available": available, "ffmpeg": ffmpeg,
            "ffprobe": ffprobe, "versions": versions,
            "hint": "Install ffmpeg (which includes ffprobe) and put "
                    "it on PATH, or set XSX_FFMPEG; MP4 export and "
                    "export validation need both."}


def dependency_report(python_executable=None, env=None):
    env = os.environ if env is None else env
    if python_executable:
        python = {"selected": probe_python(python_executable),
                  "tried": []}
    else:
        python = detect_python(env=env)
    selected = python["selected"]
    problems, warnings = [], []
    if not selected or not selected["ok"]:
        problems.append(
            f"No Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ found. Install "
            "Python from python.org (tick 'Add python.exe to PATH' and "
            "the Tcl/Tk component), then re-run install.")
    else:
        if not selected["tkinter"]:
            problems.append(
                "Tkinter is missing from the selected Python; reinstall "
                "Python with the Tcl/Tk and IDLE component enabled.")
        if not selected["pillow"]:
            warnings.append(
                f"Pillow is not installed; PNG frame render/export "
                f"will fail until you run: "
                f"\"{selected['executable']}\" -m pip install --user "
                f"\"{PILLOW_SPEC}\"")
        elif not selected["pillow_ok"]:
            warnings.append(
                f"Pillow {selected['pillow']} is outside the tested "
                f"range {PILLOW_SPEC}; the editor runs, render output "
                "is unverified on this version.")
    blender = detect_blender(env=env)
    if not blender["available"]:
        warnings.append("Blender not found (optional 3D backend). " +
                        blender["hint"])
    ffmpeg_tools = detect_ffmpeg(env=env)
    if not ffmpeg_tools["available"]:
        warnings.append("ffmpeg/ffprobe not found. " +
                        ffmpeg_tools["hint"])
    return {"python": python, "blender": blender,
            # "ffmpeg" stays the plain path for existing callers;
            # full detail lives in ffmpeg_tools.
            "ffmpeg": ffmpeg_tools["ffmpeg"],
            "ffmpeg_tools": ffmpeg_tools,
            "problems": problems, "warnings": warnings,
            "ok": not problems}


# ---------------------------------------------------------------- install
def package_files(source):
    """(relative posix path -> absolute path) for the whole package."""
    source = Path(source)
    files = {}
    missing = []
    for tree in PACKAGE_TREES:
        base = source / tree
        if not base.is_dir():
            missing.append(tree)
            continue
        for path in sorted(base.rglob("*")):
            # Symlinks are never followed: one pointing outside the
            # tree would copy arbitrary files into the package.
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(source)
            if _SKIP_DIRS & set(rel.parts):
                continue
            if path.suffix in _SKIP_SUFFIXES:
                continue
            if is_secret_path(rel.as_posix()):
                continue
            files[rel.as_posix()] = path
    for name in PACKAGE_FILES:
        if (source / name).is_file():
            files[name] = source / name
    if missing:
        raise InstallError(
            f"package source {source} is incomplete; missing: "
            + ", ".join(missing) +
            ". Run install from the extracted XSX Studio zip root "
            "(or a repo checkout), not from platform/desktop alone.")
    return files


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest(dest):
    path = Path(dest) / MANIFEST_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or \
            not isinstance(data.get("files"), dict) or \
            not all(isinstance(k, str) and isinstance(v, str)
                    for k, v in data["files"].items()):
        return None
    return data


def _atomic_write(path, data):
    """Write bytes/text via a sibling temp file + replace, so an
    interrupted install never leaves a half-written program file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    if isinstance(data, str):
        tmp.write_text(data, encoding="utf-8")
    else:
        tmp.write_bytes(data)
    os.replace(tmp, path)


def verify_package_manifest(source):
    """If ``source`` is an extracted package zip, prove every file
    still matches PACKAGE-MANIFEST.json before installing from it.

    Returns None when there is no package manifest (repo checkout),
    else a report; raises InstallError on any mismatch, missing or
    unexpected file, or traversal/secret entry in the manifest."""
    source = Path(source)
    manifest_path = source / "PACKAGE-MANIFEST.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise InstallError(
            f"PACKAGE-MANIFEST.json in {source} is unreadable: {exc}; "
            "re-extract the XSX Studio zip") from exc
    listed = manifest.get("files") if isinstance(manifest, dict) \
        else None
    if not isinstance(listed, dict):
        raise InstallError(
            "PACKAGE-MANIFEST.json has no files table; re-extract "
            "the XSX Studio zip")
    problems = []
    for rel, digest in sorted(listed.items()):
        if rel.startswith("/") or ".." in Path(rel).parts or \
                is_secret_path(rel):
            problems.append(f"unsafe manifest entry {rel!r}")
            continue
        path = source / rel
        if not path.is_file() or path.is_symlink():
            problems.append(f"missing {rel}")
        elif _sha256(path) != digest:
            problems.append(f"modified {rel}")
    actual = set(package_files(source))
    for rel in sorted(actual - set(listed)):
        problems.append(f"unexpected file {rel}")
    if problems:
        raise InstallError(
            "package contents do not match PACKAGE-MANIFEST.json "
            f"({'; '.join(problems[:8])}); the download may be "
            "corrupt or modified -- re-download and re-extract it")
    return {"ok": True, "files": len(listed),
            "version": manifest.get("version")}


def launcher_cmd_text(dest, data_dir, python_executable):
    # Every path quoted: install dirs routinely contain spaces
    # (e.g. C:\Users\First Last\AppData\Local\...).
    exe_name = Path(python_executable).name
    pythonw_name = {"python.exe": "pythonw.exe",
                    "python": "pythonw"}.get(exe_name.lower(), exe_name)
    pythonw = Path(python_executable).with_name(pythonw_name)
    return (
        "@echo off\r\n"
        "rem XSX Studio launcher (generated by installer.py)\r\n"
        f'set "XSX_STUDIO_HOME={dest}"\r\n'
        f'set "XSX_STUDIO_DATA={data_dir}"\r\n'
        f'set "PYTHONPATH={dest};{dest}\\platform\\desktop'
        ';%PYTHONPATH%"\r\n'
        f'if exist "{pythonw}" (\r\n'
        f'  start "" "{pythonw}" -m xsx_desktop.app %*\r\n'
        ") else (\r\n"
        f'  "{python_executable}" -m xsx_desktop.app %*\r\n'
        ")\r\n")


def launcher_sh_text(dest, data_dir, python_executable):
    return (
        "#!/bin/sh\n"
        "# XSX Studio launcher (generated by installer.py)\n"
        f'XSX_STUDIO_HOME="{dest}"\n'
        f'XSX_STUDIO_DATA="{data_dir}"\n'
        f'PYTHONPATH="{dest}:{Path(dest) / "platform" / "desktop"}'
        '${PYTHONPATH:+:$PYTHONPATH}"\n'
        "export XSX_STUDIO_HOME XSX_STUDIO_DATA PYTHONPATH\n"
        f'exec "{python_executable}" -m xsx_desktop.app "$@"\n')


def install(source, dest=None, data_dir=None, python_executable=None,
            repair=False, verify=True):
    """Install or repair.  Idempotent; preserves data + unknown files."""
    source = Path(source).resolve()
    dest = Path(dest).resolve() if dest else default_install_dir()
    data_dir = Path(data_dir).resolve() if data_dir else default_data_dir()
    _guard_paths(source, dest, data_dir)
    files = package_files(source)  # raises before touching dest
    package_check = verify_package_manifest(source)

    report = dependency_report(python_executable)
    selected = report["python"]["selected"]
    if not selected or not selected["ok"]:
        raise InstallError("; ".join(report["problems"]) or
                           "no usable Python found")
    python_exe = selected["executable"]

    old = _read_manifest(dest)
    dest.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "projects").mkdir(exist_ok=True)

    written, hashes = [], {}
    for rel, path in sorted(files.items()):
        target = dest / rel
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        _atomic_write(target, data)
        if _sha256(target) != digest:
            raise InstallError(
                f"copy of {rel} did not verify after writing to "
                f"{target}; check disk space/permissions and repair")
        hashes[rel] = digest
        written.append(rel)

    # Remove stale program files from a previous version (manifest
    # only -- unknown/user files in dest are never deleted here).
    removed_stale = []
    if old:
        for rel in sorted(set(old.get("files", {})) - set(hashes)):
            stale = dest / rel
            if stale.is_file() and _is_within(stale, dest):
                stale.unlink()
                removed_stale.append(rel)

    _atomic_write(dest / LAUNCHER_CMD,
                  launcher_cmd_text(dest, data_dir, python_exe))
    sh = dest / LAUNCHER_SH
    _atomic_write(sh, launcher_sh_text(dest, data_dir, python_exe))
    try:
        sh.chmod(0o755)
    except OSError:
        pass

    manifest = {
        "format": "xsx-studio-install", "version": VERSION,
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "repair": bool(repair), "source": str(source),
        "dest": str(dest), "data_dir": str(data_dir),
        "python": python_exe, "files": hashes,
        "launchers": [LAUNCHER_CMD, LAUNCHER_SH],
    }
    _atomic_write(dest / MANIFEST_NAME,
                  json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    result = {"ok": True, "repair": bool(repair), "dest": str(dest),
              "data_dir": str(data_dir), "python": selected,
              "blender": report["blender"],
              "ffmpeg_tools": report["ffmpeg_tools"],
              "package_manifest": package_check,
              "warnings": report["warnings"],
              "files_written": len(written),
              "removed_stale": removed_stale,
              "launcher": str(dest / LAUNCHER_CMD)}
    if verify:
        result["verification"] = verify_install(dest, python_exe)
        result["ok"] = bool(result["verification"]["ok"])
    return result


def verify_install(dest, python_executable=None):
    """Hash-check manifest files and import the installed packages
    with only the install dir on PYTHONPATH (clean-install proof)."""
    dest = Path(dest)
    manifest = _read_manifest(dest)
    if not manifest:
        return {"ok": False, "error": f"no install manifest in {dest}"}
    missing, corrupt = [], []
    for rel, digest in manifest.get("files", {}).items():
        path = dest / rel
        if not _is_within(path, dest):
            corrupt.append(rel)  # manifest entry escapes the install
        elif not path.is_file():
            missing.append(rel)
        elif _sha256(path) != digest:
            corrupt.append(rel)
    import_check = None
    python_exe = python_executable or manifest.get("python") \
        or sys.executable
    if not missing and not corrupt:
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(dest), str(dest / "platform" / "desktop")])
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        # studio_addon is hash-checked above but not imported: it
        # requires bpy and only loads inside Blender.
        code = ("import xsx, xsx_desktop.controller, xsx_desktop.templates,"
                " xsx_sync.server; print(xsx.__version__)")
        # xsx_sync lives under platform/sync in the layout.
        env["PYTHONPATH"] += os.pathsep + str(dest / "platform" / "sync")
        try:
            proc = subprocess.run([python_exe, "-c", code], env=env,
                                  capture_output=True, text=True,
                                  timeout=60, cwd=str(dest))
            import_check = {"ok": proc.returncode == 0,
                            "stdout": proc.stdout.strip()[-500:],
                            "stderr": proc.stderr.strip()[-1000:]}
        except Exception as exc:
            import_check = {"ok": False, "stderr": str(exc)}
    ok = not missing and not corrupt and bool(
        import_check and import_check["ok"])
    return {"ok": ok, "files": len(manifest.get("files", {})),
            "missing": missing, "corrupt": corrupt,
            "import_check": import_check}


def uninstall(dest=None, data_dir=None, purge_data=False):
    """Remove manifest-listed program files only.

    Data directory and unknown files in the install dir survive
    unless ``purge_data`` is explicitly True (data only; unknown
    files are still reported, and the install dir itself is removed
    only when it becomes empty).
    """
    dest = Path(dest).resolve() if dest else default_install_dir()
    manifest = _read_manifest(dest)
    if not manifest:
        raise InstallError(
            f"no XSX Studio install manifest in {dest}; refusing to "
            "delete an unknown directory")
    data_dir = Path(data_dir).resolve() if data_dir else Path(
        manifest.get("data_dir") or default_data_dir())
    # Validate the purge target BEFORE deleting anything: a bad
    # --data must fail with the install still intact, not after.
    if purge_data and data_dir.exists():
        if _is_within(data_dir, dest) or _is_within(dest, data_dir) \
                or data_dir in (Path.home().resolve(),
                                Path(data_dir.anchor)):
            raise InstallError(
                f"refusing to purge data dir {data_dir}: it overlaps "
                f"the install directory {dest} or is a system/home "
                "directory. Nothing was deleted.")
    removed = []
    for rel in sorted(manifest.get("files", {})):
        path = dest / rel
        if path.is_file() and _is_within(path, dest):
            path.unlink()
            removed.append(rel)
    launchers = manifest.get("launchers", [LAUNCHER_CMD, LAUNCHER_SH])
    if not isinstance(launchers, list):
        launchers = [LAUNCHER_CMD, LAUNCHER_SH]
    for name in launchers:
        if not isinstance(name, str):
            continue
        path = dest / name
        # A tampered manifest must not delete outside the install.
        if path.is_file() and _is_within(path, dest):
            path.unlink()
            removed.append(name)
    (dest / MANIFEST_NAME).unlink(missing_ok=True)
    # Prune now-empty directories, deepest first.
    for path in sorted((p for p in dest.rglob("*") if p.is_dir()),
                       key=lambda p: len(p.parts), reverse=True):
        try:
            path.rmdir()
        except OSError:
            pass
    preserved = sorted(
        p.relative_to(dest).as_posix()
        for p in dest.rglob("*") if p.is_file()) if dest.exists() else []
    dest_removed = False
    if dest.exists() and not any(dest.iterdir()):
        dest.rmdir()
        dest_removed = True
    data_purged = False
    if purge_data and data_dir.exists():
        shutil.rmtree(data_dir)  # target validated above
        data_purged = True
    return {"ok": True, "dest": str(dest), "removed": len(removed),
            "preserved_files": preserved, "dest_removed": dest_removed,
            "data_dir": str(data_dir),
            "data_preserved": data_dir.exists() and not data_purged,
            "data_purged": data_purged}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="xsx-installer")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "repair"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--source", default=None)
        cmd.add_argument("--dest", default=None)
        cmd.add_argument("--data", default=None)
        cmd.add_argument("--python", default=None)
        cmd.add_argument("--no-verify", action="store_true")
    cmd = sub.add_parser("uninstall")
    cmd.add_argument("--dest", default=None)
    cmd.add_argument("--data", default=None)
    cmd.add_argument("--purge-data", action="store_true")
    cmd = sub.add_parser("check")
    cmd.add_argument("--python", default=None)
    cmd.add_argument("--dest", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command in ("install", "repair"):
            source = args.source or find_package_root()
            if not source:
                raise InstallError(
                    "could not locate package root (xsx/ + "
                    "platform/desktop/); pass --source")
            result = install(source, args.dest, args.data, args.python,
                             repair=args.command == "repair",
                             verify=not args.no_verify)
        elif args.command == "uninstall":
            result = uninstall(args.dest, args.data, args.purge_data)
        else:
            result = dependency_report(args.python)
            if args.dest:
                result["install"] = verify_install(args.dest, args.python)
                result["ok"] = result["ok"] and result["install"]["ok"]
    except InstallError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
