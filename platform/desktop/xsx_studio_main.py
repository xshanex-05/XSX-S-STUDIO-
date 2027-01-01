"""Frozen-app entry point (PyInstaller) and plain script entry.

Adds the package root and platform/desktop to sys.path when run from
a source/zip layout; under PyInstaller the bundled modules are
already importable and the path inserts are harmless no-ops.
"""
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent
for _candidate in (_here.parents[1], _here):  # repo root, desktop dir
    if (_candidate / "xsx").is_dir() or \
            (_candidate / "xsx_desktop").is_dir():
        sys.path.insert(0, str(_candidate))

from xsx_desktop.app import main  # noqa: E402

if __name__ == "__main__":
    main()
