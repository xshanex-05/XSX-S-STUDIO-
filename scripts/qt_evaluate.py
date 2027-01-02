#!/usr/bin/env python3
"""Evaluate PySide6 as a candidate desktop UI toolkit -- by
measurement, not by opinion.

What this script does:

* probes whether PySide6 is importable in *this* environment and,
  if so, its distribution/Qt versions and installed size;
* optionally (``--smoke``, default on when importable) builds a
  small offscreen prototype widget tree shaped like an animation
  studio shell (timeline table with N rows, inspector form,
  viewport placeholder) and measures import time, application
  startup, widget construction and model population;
* scores those measurements against explicit thresholds and
  writes a decision report (JSON and/or Markdown).

What it never does: invent numbers.  When PySide6 is absent (the
current state of this repo's environment), every performance
check is ``unknown`` with the reason named, and the decision is
``blocked`` -- availability itself is the measured failure.  A
decision to adopt can only come from a run where the checks were
actually measured.

Usage:
    python scripts/qt_evaluate.py                 # report to stdout
    python scripts/qt_evaluate.py --json out.json --markdown out.md
    python scripts/qt_evaluate.py --require       # exit 1 if blocked
"""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Optional

# Measurable decision thresholds.  These are the bar, stated up
# front so a report can be checked against them.
THRESHOLDS = {
    "min_pyside_version": (6, 5),
    "max_import_ms": 3000.0,
    "max_app_startup_ms": 3000.0,
    "max_prototype_build_ms": 2000.0,
    "max_model_rows_ms": 1000.0,
    "prototype_rows": 1000,
}


def _version_tuple(text: Optional[str]) -> Optional[tuple[int, ...]]:
    if not text:
        return None
    parts = []
    for chunk in str(text).split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or None


def probe_availability() -> dict[str, Any]:
    """Is PySide6 here, and what exactly is here?  No imports of
    Qt GUI modules happen in this step beyond the package itself,
    and import time is measured when it succeeds."""
    probe: dict[str, Any] = {
        "find_spec": importlib.util.find_spec("PySide6") is not None,
        "importable": False,
        "import_error": None,
        "import_ms": None,
        "pyside_version": None,
        "qt_version": None,
        "distribution_version": None,
        "installed_size_mb": None,
        "module_file": None,
    }
    if not probe["find_spec"]:
        probe["import_error"] = "PySide6 is not installed " \
                                "(find_spec returned None)"
        return probe
    started = time.perf_counter()
    try:
        module = importlib.import_module("PySide6")
    except Exception as exc:  # broken install is a measurement too
        probe["import_error"] = f"{type(exc).__name__}: {exc}"
        probe["import_ms"] = (time.perf_counter() - started) * 1000.0
        return probe
    probe["import_ms"] = (time.perf_counter() - started) * 1000.0
    probe["importable"] = True
    probe["pyside_version"] = getattr(module, "__version__", None)
    probe["module_file"] = getattr(module, "__file__", None)
    try:
        probe["distribution_version"] = importlib.metadata.version(
            "PySide6")
    except importlib.metadata.PackageNotFoundError:
        probe["distribution_version"] = None
    try:
        from PySide6.QtCore import qVersion

        probe["qt_version"] = qVersion()
    except Exception as exc:
        probe["import_error"] = f"QtCore unavailable: {exc}"
    probe["installed_size_mb"] = _installed_size_mb()
    return probe


def _installed_size_mb() -> Optional[float]:
    """Sum of the PySide6 distribution's files, when the metadata
    lists them; ``None`` (unknown) otherwise -- never estimated."""
    try:
        distribution = importlib.metadata.distribution("PySide6")
    except importlib.metadata.PackageNotFoundError:
        return None
    files = distribution.files
    if not files:
        return None
    total = 0
    counted = 0
    for entry in files:
        try:
            path = Path(distribution.locate_file(entry))
            if path.is_file():
                total += path.stat().st_size
                counted += 1
        except OSError:
            continue
    if not counted:
        return None
    return round(total / (1024.0 * 1024.0), 2)


def run_prototype_smoke(rows: int = THRESHOLDS["prototype_rows"]
                        ) -> dict[str, Any]:
    """Build an offscreen studio-shell prototype and measure it.

    Only called when PySide6 imported successfully.  Uses the
    offscreen platform plugin so no display is needed; if even
    that fails, the failure is the reported result.
    """
    result: dict[str, Any] = {
        "attempted": True, "ok": False, "error": None,
        "platform_plugin": None, "app_startup_ms": None,
        "prototype_build_ms": None, "model_rows": rows,
        "model_rows_ms": None, "widget_count": None,
    }
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    result["platform_plugin"] = os.environ["QT_QPA_PLATFORM"]
    try:
        started = time.perf_counter()
        from PySide6.QtCore import QAbstractTableModel, Qt
        from PySide6.QtWidgets import (QApplication, QFormLayout,
                                       QGroupBox, QLabel, QLineEdit,
                                       QMainWindow, QSplitter,
                                       QTableView, QVBoxLayout,
                                       QWidget)

        app = QApplication.instance() or QApplication(
            ["qt_evaluate", "-platform", "offscreen"])
        result["app_startup_ms"] = (
            time.perf_counter() - started) * 1000.0

        class TimelineModel(QAbstractTableModel):
            """Frame/channel rows like an animation timeline."""

            def __init__(self, count: int) -> None:
                super().__init__()
                self._rows = [(frame, f"channel_{frame % 24}",
                               frame / 24.0) for frame in range(count)]

            def rowCount(self, parent=None):  # noqa: N802 (Qt API)
                return len(self._rows)

            def columnCount(self, parent=None):  # noqa: N802
                return 3

            def data(self, index, role=Qt.ItemDataRole.DisplayRole):
                if role != Qt.ItemDataRole.DisplayRole:
                    return None
                return str(self._rows[index.row()][index.column()])

        started = time.perf_counter()
        window = QMainWindow()
        window.setWindowTitle("XSX Studio (Qt prototype)")
        splitter = QSplitter()
        timeline = QTableView()
        inspector = QGroupBox("Inspector")
        form = QFormLayout(inspector)
        for label in ("Name", "Frame", "Channel", "Value"):
            form.addRow(label, QLineEdit())
        viewport = QWidget()
        viewport_layout = QVBoxLayout(viewport)
        viewport_layout.addWidget(QLabel("Viewport placeholder"))
        splitter.addWidget(timeline)
        splitter.addWidget(viewport)
        splitter.addWidget(inspector)
        window.setCentralWidget(splitter)
        window.resize(960, 540)
        window.show()
        app.processEvents()
        result["prototype_build_ms"] = (
            time.perf_counter() - started) * 1000.0
        result["widget_count"] = len(window.findChildren(QWidget))

        started = time.perf_counter()
        model = TimelineModel(rows)
        timeline.setModel(model)
        app.processEvents()
        result["model_rows_ms"] = (
            time.perf_counter() - started) * 1000.0
        result["ok"] = True
        window.close()
        app.processEvents()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _check(name: str, measured: Any, threshold: Any,
           passed: Optional[bool], note: str = "") -> dict[str, Any]:
    return {"name": name, "measured": measured,
            "threshold": threshold,
            "status": ("pass" if passed else "fail")
            if passed is not None else "unknown",
            "note": note}


def evaluate(smoke: bool = True,
             rows: int = THRESHOLDS["prototype_rows"]) -> dict[str, Any]:
    """Probe + (optionally) smoke + scored decision report."""
    availability = probe_availability()
    checks: list[dict[str, Any]] = []
    checks.append(_check(
        "pyside6_importable", availability["importable"], True,
        availability["importable"],
        availability["import_error"] or ""))
    version = _version_tuple(availability["pyside_version"]
                             or availability["distribution_version"])
    checks.append(_check(
        "pyside6_version",
        availability["pyside_version"]
        or availability["distribution_version"],
        ".".join(str(v) for v in THRESHOLDS["min_pyside_version"])
        + " or newer",
        (version >= THRESHOLDS["min_pyside_version"])
        if version else None,
        "" if version else "no version to measure (not installed)"))
    import_ms = availability["import_ms"]
    checks.append(_check(
        "import_ms", import_ms, THRESHOLDS["max_import_ms"],
        (import_ms <= THRESHOLDS["max_import_ms"])
        if import_ms is not None else None,
        "" if import_ms is not None else "not measured: no import"))

    smoke_result: Optional[dict[str, Any]] = None
    if smoke and availability["importable"]:
        smoke_result = run_prototype_smoke(rows=rows)
    elif smoke:
        smoke_result = {"attempted": False, "ok": False,
                        "error": "not attempted: PySide6 is not "
                                 "importable in this environment"}
    if smoke_result is not None:
        for name, key, threshold_key in (
                ("app_startup_ms", "app_startup_ms",
                 "max_app_startup_ms"),
                ("prototype_build_ms", "prototype_build_ms",
                 "max_prototype_build_ms"),
                ("model_rows_ms", "model_rows_ms",
                 "max_model_rows_ms")):
            measured = smoke_result.get(key)
            checks.append(_check(
                name, measured, THRESHOLDS[threshold_key],
                (measured <= THRESHOLDS[threshold_key])
                if measured is not None else None,
                smoke_result.get("error") or ""))

    decision, rationale = _decide(availability, checks, smoke_result)
    return {
        "format": "xsx-qt-evaluation", "version": 1,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "display": os.environ.get("DISPLAY"),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM"),
        },
        "thresholds": {k: (list(v) if isinstance(v, tuple) else v)
                       for k, v in THRESHOLDS.items()},
        "availability": availability,
        "prototype_smoke": smoke_result,
        "checks": checks,
        "decision": decision,
        "rationale": rationale,
        "next_step": _next_step(decision),
    }


def _decide(availability: dict[str, Any],
            checks: list[dict[str, Any]],
            smoke_result: Optional[dict[str, Any]]
            ) -> tuple[str, str]:
    if not availability["importable"]:
        return ("blocked",
                "PySide6 is not importable in this environment "
                f"({availability['import_error']}), so no "
                "performance or prototype claim can be measured "
                "here. Availability is the failing check; every "
                "other check is unknown, not passed.")
    failed = [c["name"] for c in checks if c["status"] == "fail"]
    unknown = [c["name"] for c in checks if c["status"] == "unknown"]
    if failed:
        return ("defer",
                f"Measured checks failed: {failed}. Revisit after "
                "addressing them or re-measuring on target "
                "hardware.")
    if unknown or smoke_result is None or not smoke_result.get("ok"):
        missing = unknown or ["prototype smoke"]
        return ("trial",
                "PySide6 imports and measured checks pass, but "
                f"these remain unknown: {missing}. Run the full "
                "smoke before adopting.")
    return ("adopt_candidate",
            "All measured checks pass, including the offscreen "
            "prototype smoke. This supports a trial build; it is "
            "not a substitute for testing on the target desktop "
            "(Windows packaging, HiDPI, GPU viewport).")


def _next_step(decision: str) -> str:
    return {
        "blocked": "Install PySide6 in a throwaway venv "
                   "(pip install PySide6) and re-run this script "
                   "there; do not adopt on unmeasured claims.",
        "defer": "Address the failing measured checks, then "
                 "re-run.",
        "trial": "Run with --smoke (default) on the target "
                 "machine and re-check the unknown rows.",
        "adopt_candidate": "Build a small real shell (timeline + "
                           "inspector + viewport) and measure "
                           "packaging size/startup on Windows.",
    }[decision]


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# PySide6 evaluation",
        "",
        f"Decision: **{report['decision']}**",
        "",
        report["rationale"],
        "",
        f"Next step: {report['next_step']}",
        "",
        "## Environment",
        "",
    ]
    for key, value in report["environment"].items():
        lines.append(f"- {key}: {value}")
    lines += ["", "## Availability (measured)", ""]
    for key, value in report["availability"].items():
        lines.append(f"- {key}: {value}")
    lines += ["", "## Checks", "",
              "| check | measured | threshold | status | note |",
              "|---|---|---|---|---|"]
    for check in report["checks"]:
        measured = check["measured"]
        if isinstance(measured, float):
            measured = f"{measured:.1f}"
        lines.append(
            f"| {check['name']} | {measured} | "
            f"{check['threshold']} | {check['status']} | "
            f"{check['note']} |")
    smoke = report.get("prototype_smoke")
    lines += ["", "## Prototype smoke", ""]
    if smoke is None:
        lines.append("Not run.")
    else:
        for key, value in smoke.items():
            if isinstance(value, float):
                value = f"{value:.1f}"
            lines.append(f"- {key}: {value}")
    lines += ["",
              "Unknown means not measured in this environment. "
              "No number in this report is estimated.",
              ""]
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure PySide6 availability/performance and "
                    "generate a decision report (no fake numbers).")
    parser.add_argument("--json", metavar="PATH",
                        help="write the JSON report to PATH")
    parser.add_argument("--markdown", metavar="PATH",
                        help="write the Markdown report to PATH")
    parser.add_argument("--no-smoke", action="store_true",
                        help="skip the offscreen prototype smoke")
    parser.add_argument("--rows", type=int,
                        default=THRESHOLDS["prototype_rows"],
                        help="timeline rows in the prototype smoke")
    parser.add_argument("--require", action="store_true",
                        help="exit 1 unless the decision is "
                             "adopt_candidate/trial")
    args = parser.parse_args(argv)
    report = evaluate(smoke=not args.no_smoke, rows=args.rows)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    markdown = render_markdown(report)
    if args.markdown:
        Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
        Path(args.markdown).write_text(markdown, encoding="utf-8")
    if not args.json and not args.markdown:
        print(markdown)
    else:
        print(f"decision: {report['decision']}")
        print(report["rationale"])
    if args.require and report["decision"] not in (
            "adopt_candidate", "trial"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
