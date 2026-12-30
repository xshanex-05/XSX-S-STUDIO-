"""Loader for the render v5 C post-pass core (rendering/_post.c).

Same contract as the rasteriser loader in mesh_renderer: compile
on demand into rendering/.cache (temp-dir fallback), cache by
source mtime, XSX_NO_C=1 disables, any failure returns None and
callers use their NumPy fallback -- the engine never depends on
the accelerator for correctness, only for speed.

Compile is race-safe for the demo's process pool: each worker
builds to a pid-unique temp file and os.replace()s it into
place, so a concurrent reader never sees a half-written .so.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import tempfile

_LIB = None
_TRIED = False


def load_post_core():
    """Return the ctypes library with xsx_apply_shadow /
    xsx_planar_reflection bound, or None (no compiler / disabled
    / compile failed).  Result is cached per process."""
    global _LIB, _TRIED
    if _TRIED:
        return _LIB
    _TRIED = True
    if os.environ.get("XSX_NO_C"):
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, "_post.c")
    if not os.path.exists(src):
        return None
    candidates = [os.path.join(here, ".cache"),
                  os.path.join(tempfile.gettempdir(),
                               "xsx_studio_cache")]
    for cache in candidates:
        try:
            os.makedirs(cache, exist_ok=True)
            so = os.path.join(cache, "_post.so")
            if (not os.path.exists(so)
                    or os.path.getmtime(so) < os.path.getmtime(src)):
                tmp = os.path.join(
                    cache, f"_post.{os.getpid()}.so")
                subprocess.run(
                    ["cc", "-O3", "-shared", "-fPIC",
                     "-ffp-contract=off", "-fno-math-errno",
                     "-o", tmp, src, "-lm"],
                    check=True, capture_output=True, timeout=120)
                os.replace(tmp, so)
            lib = ctypes.CDLL(so)
            lib.xsx_apply_shadow.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_int,
                ctypes.c_void_p, ctypes.c_int,
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_void_p]
            lib.xsx_apply_shadow.restype = ctypes.c_int
            lib.xsx_planar_reflection.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_int,
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
            lib.xsx_planar_reflection.restype = ctypes.c_int
            _LIB = lib
            return _LIB
        except Exception:
            continue
    return None
