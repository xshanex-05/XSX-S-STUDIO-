"""Blender adapter for lip-sync timelines (XSX Studio).

Connects an ``audio.lipsync`` timeline (format ``xsx-lipsync/1``,
as written by ``audio.lipsync`` / ``audio.lipsync_prep``) to the
replacement-face system in ``blender/handmade_system.py``::

    class ReplacementFaces:
        def __init__(self, originals)          # {"mouth": [objs]}
        def add_variant(self, name, objects, hides=())
        def set_schedule(self, schedule)       # [(t0, t1, name)]
        def active(self, t) -> name | None     # None = neutral face
        def apply(self, t, frame)              # hide_render keyframes

This module is deliberately bpy-free and import-safe (stdlib only,
no side effects): it builds the schedule / frame table as plain
data, and ``apply_to_replacement_faces`` duck-types the faces
object, so the same code is unit-tested with a fake in plain
Python and run for real inside Blender.  It never imports
``handmade_system`` (which imports bpy).

Variant naming: shape -> sculpted mouth variant.  REST maps to
``None`` by default, i.e. no schedule entry, so ReplacementFaces
shows the neutral original mouth during pauses.  Sculpt one
variant per shape you use (``mouth_a`` ... ``mouth_fv``), each
hiding the ``mouth`` original group, or pass a custom
``variant_map`` (e.g. reuse expression variants, or map REST to a
sculpted ``mouth_rest``).

Stop-motion quantisation: with ``fps`` set (default 12, the studio
held-pose rate), segment boundaries snap to the frame grid.
Sub-frame vowel beats are dropped; sub-frame MBP/CLOSED/FV beats
are extended to one full frame, because a closure the audience
never sees is a missed consonant.  Overlaps created by that
extension trim the following segment, never the closure.

Honest limits: this is plumbing.  No ``mouth_*`` variants are
sculpted yet and no real voice take has been reviewed, so nothing
here proves the lip-sync looks right.  Exports carry
``audio_verified: false`` copied from the timeline.

Inside Blender (repo root on sys.path)::

    import json, sys
    sys.path.insert(0, "/path/to/xsx-studio")
    sys.path.insert(0, "/path/to/xsx-studio/blender")
    import handmade_system as H
    from audio.lipsync_blender import apply_to_replacement_faces

    faces = H.ReplacementFaces({"mouth": [mouth_obj]})
    faces.add_variant("mouth_a", [mouth_a_obj], hides=["mouth"])
    # ... one add_variant per shape in the timeline ...
    timeline = json.load(open("owner_take_my_lipsync.json"))
    report = apply_to_replacement_faces(faces, timeline, fps=12)
    print(report["missing_variants"])   # sculpt these next
    # then per frame: faces.apply(t_seconds, frame_number)

CLI (plain Python, no Blender needed):
    python3 -m audio.lipsync_blender take_lipsync.json --fps 12 \
        --out-json take_blender.json --out-csv take_blender.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

try:
    from audio import lipsync
except ImportError:                       # run as a plain script
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lipsync

# Shape -> ReplacementFaces variant name (None = neutral original).
DEFAULT_VARIANT_MAP = {
    "REST": None,
    "CLOSED": "mouth_closed",
    "MBP": "mouth_mbp",
    "A": "mouth_a",
    "E": "mouth_e",
    "I": "mouth_i",
    "O": "mouth_o",
    "U": "mouth_u",
    "FV": "mouth_fv",
}

# Beats that must survive frame quantisation even when sub-frame.
_PROTECTED_SHAPES = frozenset(("MBP", "CLOSED", "FV"))


def _variant_map(variant_map):
    merged = dict(DEFAULT_VARIANT_MAP)
    if variant_map:
        unknown = set(variant_map) - set(lipsync.SHAPES)
        if unknown:
            raise ValueError("unknown shape(s) in variant_map: %s"
                             % ", ".join(sorted(unknown)))
        merged.update(variant_map)
    return merged


def _segments(timeline):
    """Timeline segments, deriving them from frames if absent."""
    if timeline.get("segments"):
        return [dict(shape=s["shape"], start=float(s["start"]),
                     end=float(s["end"]))
                for s in timeline["segments"]]
    segments = []
    for fr in timeline.get("frames", []):
        start, end = float(fr["t"]), float(fr["t"]) + float(fr["dur"])
        if segments and segments[-1]["shape"] == fr["shape"] \
                and abs(segments[-1]["end"] - start) < 1e-6:
            segments[-1]["end"] = end
        else:
            segments.append(dict(shape=fr["shape"], start=start, end=end))
    return segments


def schedule_entries(timeline, variant_map=None, fps=12.0,
                     offset_s=0.0):
    """[{t_start, t_end, shape, variant}] ready for ReplacementFaces.

    fps=None keeps exact segment times; otherwise boundaries snap
    to the 1/fps grid (see module docstring for closure rules).
    offset_s shifts the schedule (on top of any offset already
    baked into the timeline by lipsync --offset-ms).  Entries are
    sorted, non-overlapping, clipped to t >= 0, and adjacent
    entries with the same variant are merged.
    """
    if fps is not None and fps <= 0:
        raise ValueError("fps must be > 0 or None")
    if not math.isfinite(offset_s):
        raise ValueError("offset_s must be finite")
    vmap = _variant_map(variant_map)
    entries = []
    for seg in _segments(timeline):
        shape = seg["shape"]
        if shape not in vmap:
            raise ValueError(f"unknown shape in timeline: {shape!r}")
        variant = vmap[shape]
        if variant is None:               # neutral original shows
            continue
        start = seg["start"] + offset_s
        end = seg["end"] + offset_s
        if end <= 0:
            continue
        start = max(0.0, start)
        if fps is not None:
            start_f = int(round(start * fps))
            end_f = int(round(end * fps))
            if end_f <= start_f:
                if shape in _PROTECTED_SHAPES:
                    end_f = start_f + 1   # closure gets one frame
                else:
                    continue              # sub-frame vowel: drop
            start, end = start_f / fps, end_f / fps
        if end <= start:
            continue
        entries.append(dict(t_start=round(start, 4),
                            t_end=round(end, 4),
                            shape=shape, variant=variant))
    entries.sort(key=lambda e: (e["t_start"], e["t_end"]))
    # Resolve overlaps: a protected closure keeps its frame and the
    # following entry starts after it; otherwise the earlier entry
    # is trimmed to the next start.
    resolved = []
    for entry in entries:
        if resolved and entry["t_start"] < resolved[-1]["t_end"]:
            prev = resolved[-1]
            if prev["shape"] in _PROTECTED_SHAPES:
                entry = dict(entry, t_start=prev["t_end"])
                if entry["t_end"] <= entry["t_start"]:
                    continue
            else:
                prev["t_end"] = entry["t_start"]
                if prev["t_end"] <= prev["t_start"]:
                    resolved.pop()
        if resolved and resolved[-1]["variant"] == entry["variant"] \
                and abs(resolved[-1]["t_end"] - entry["t_start"]) < 1e-6:
            resolved[-1]["t_end"] = entry["t_end"]
            resolved[-1]["shape"] = entry["shape"]
        else:
            resolved.append(entry)
    return resolved


def timeline_to_schedule(timeline, variant_map=None, fps=12.0,
                         offset_s=0.0):
    """[(t_start, t_end, variant_name)] for faces.set_schedule()."""
    return [(e["t_start"], e["t_end"], e["variant"])
            for e in schedule_entries(timeline, variant_map, fps,
                                      offset_s)]


def required_variants(timeline, variant_map=None, fps=12.0,
                      offset_s=0.0):
    """Sorted variant names this timeline needs sculpted."""
    return sorted({e["variant"] for e in
                   schedule_entries(timeline, variant_map, fps,
                                    offset_s)})


def validate_schedule(schedule, available_variants=None):
    """Issue strings for a [(t0, t1, name)] schedule ([] = clean)."""
    issues = []
    prev_end = None
    for item in schedule:
        try:
            start, end, name = item
        except (TypeError, ValueError):
            issues.append(f"malformed schedule entry: {item!r}")
            continue
        if end <= start:
            issues.append(f"{name}: end {end} <= start {start}")
        if start < 0:
            issues.append(f"{name}: starts before 0 ({start})")
        if prev_end is not None and start < prev_end:
            issues.append(f"{name}: overlaps previous entry "
                          f"(starts {start}, previous ends {prev_end})")
        if available_variants is not None \
                and name not in available_variants:
            issues.append(f"{name}: variant not sculpted/registered")
        prev_end = max(prev_end or end, end)
    return issues


def apply_to_replacement_faces(faces, timeline, variant_map=None,
                               fps=12.0, offset_s=0.0, strict=False):
    """Set a ReplacementFaces schedule from a lip-sync timeline.

    Duck-typed: `faces` needs set_schedule() and, to report
    missing variants, a `variants` dict like the real class.
    Missing variants are reported, not hidden: ReplacementFaces
    would silently show the neutral mouth for them, so with
    strict=True this raises before touching the schedule instead.
    Returns a report dict; the caller still drives faces.apply()
    per frame (this module never touches bpy objects).
    """
    if not hasattr(faces, "set_schedule"):
        raise TypeError("faces object has no set_schedule() -- "
                        "expected handmade_system.ReplacementFaces")
    entries = schedule_entries(timeline, variant_map, fps, offset_s)
    schedule = [(e["t_start"], e["t_end"], e["variant"])
                for e in entries]
    available = set(getattr(faces, "variants", {}) or {})
    needed = {e["variant"] for e in entries}
    missing = sorted(needed - available)
    if strict and missing:
        raise ValueError(
            "missing replacement-face variant(s): %s -- sculpt and "
            "add_variant() them first, or pass strict=False to "
            "schedule anyway (neutral mouth shows for those beats)"
            % ", ".join(missing))
    faces.set_schedule(schedule)
    rest_s = sum(s["end"] - s["start"] for s in _segments(timeline)
                 if _variant_map(variant_map)[s["shape"]] is None)
    return dict(schedule=schedule, entries=entries,
                required_variants=sorted(needed),
                missing_variants=missing,
                neutral_rest_s=round(rest_s, 4),
                issues=validate_schedule(schedule, available or None))


def frame_table(timeline, variant_map=None, fps=12.0, start_frame=1,
                offset_s=0.0):
    """Per-Blender-frame rows: frame/t/shape/variant/params/weights.

    Frame numbers start at start_frame (Blender convention: 1,
    t = (frame - start_frame) / fps, matching leap2_firstlight's
    apply(t, fr) loop).  Shape/variant come from the quantised
    schedule, so the table shows exactly what ReplacementFaces
    will show at that frame; jaw/round/width and coarticulation
    weights come from the timeline frame at that time.
    """
    if fps is None or fps <= 0:
        raise ValueError("fps must be > 0 for a frame table")
    vmap = _variant_map(variant_map)
    segments = _segments(timeline)
    if not segments:
        return []
    entries = schedule_entries(timeline, variant_map, fps, offset_s)
    end_s = max(s["end"] for s in segments) + offset_s
    n_frames = max(1, int(math.ceil(end_s * fps)))
    rows = []
    for idx in range(n_frames):
        t = idx / fps
        shape, variant = "REST", vmap["REST"]
        for entry in entries:
            if entry["t_start"] <= t < entry["t_end"]:
                shape, variant = entry["shape"], entry["variant"]
                break
        fr = lipsync.shape_at(timeline, t - offset_s)
        if fr is None and timeline.get("frames"):
            # Outside frame coverage (offset edges): nearest frame.
            fr = min(timeline["frames"],
                     key=lambda f: abs(f["t"] - (t - offset_s)))
        params = lipsync.SHAPE_PARAMS[shape]
        same = fr is not None and fr["shape"] == shape
        rows.append(dict(
            frame=start_frame + idx, t=round(t, 4), shape=shape,
            variant=variant,
            jaw_open=(fr["jaw_open"] if same else params["jaw_open"]),
            lip_round=(fr["lip_round"] if same
                       else params["lip_round"]),
            lip_width=(fr["lip_width"] if same
                       else params["lip_width"]),
            weights=((fr.get("weights") or {shape: 1.0})
                     if same else {shape: 1.0})))
    return rows


def blender_export(timeline, variant_map=None, fps=12.0,
                   start_frame=1, offset_s=0.0):
    """JSON-serialisable Blender export dict (schedule + frames)."""
    entries = schedule_entries(timeline, variant_map, fps, offset_s)
    return dict(
        format="xsx-lipsync-blender/1",
        source=timeline.get("source", ""),
        audio_verified=bool(timeline.get("audio_verified", False)),
        fps=fps, start_frame=start_frame, offset_s=offset_s,
        variant_map=_variant_map(variant_map),
        required_variants=sorted({e["variant"] for e in entries}),
        schedule=entries,
        frames=frame_table(timeline, variant_map, fps, start_frame,
                           offset_s),
        limitations=("Schedule/frame plumbing only. No mouth_* "
                     "variants are sculpted yet and no real voice "
                     "take has been reviewed at phone size; "
                     "audio_verified stays false until then."))


def write_blender_json(timeline, path, **kw):
    payload = blender_export(timeline, **kw)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2)
                 + "\n")
    return payload


def write_blender_csv(timeline, path, variant_map=None, fps=12.0,
                      start_frame=1, offset_s=0.0):
    """Frame CSV: one row per Blender frame, weight per shape.

    Usable as-is for shape-key drivers / spreadsheet eyeballing:
    frame,t_s,shape,variant,jaw_open,lip_round,lip_width,w_<shape>...
    """
    rows = frame_table(timeline, variant_map, fps, start_frame,
                       offset_s)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["frame", "t_s", "shape", "variant",
                         "jaw_open", "lip_round", "lip_width"]
                        + ["w_" + s for s in lipsync.SHAPES])
        for row in rows:
            writer.writerow(
                [row["frame"], f"{row['t']:.4f}", row["shape"],
                 row["variant"] or "", f"{row['jaw_open']:.3f}",
                 f"{row['lip_round']:.3f}", f"{row['lip_width']:.3f}"]
                + [f"{row['weights'].get(s, 0.0):.3f}"
                   for s in lipsync.SHAPES])
    return rows


def load_timeline(path):
    """Load a lipsync/prep JSON timeline; ValueError if not one."""
    with open(path, encoding="utf-8") as fh:
        timeline = json.load(fh)
    if not isinstance(timeline, dict) \
            or not str(timeline.get("format", "")).startswith(
                "xsx-lipsync/"):
        raise ValueError(
            f"{path}: not an xsx-lipsync timeline JSON "
            "(run audio.lipsync_prep on the WAV first)")
    return timeline


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Adapt a lip-sync timeline JSON to a Blender "
                    "ReplacementFaces schedule + frame table")
    ap.add_argument("timeline", help="*_lipsync.json from lipsync_prep")
    ap.add_argument("--fps", type=float, default=12.0,
                    help="frame grid (default 12, stop-motion rate)")
    ap.add_argument("--start-frame", type=int, default=1)
    ap.add_argument("--offset-ms", type=float, default=0.0,
                    help="extra schedule shift; positive = mouth later")
    ap.add_argument("--out-json", help="write Blender JSON here")
    ap.add_argument("--out-csv", help="write per-frame CSV here")
    args = ap.parse_args(argv)
    try:
        timeline = load_timeline(args.timeline)
        export = blender_export(timeline, fps=args.fps,
                                start_frame=args.start_frame,
                                offset_s=args.offset_ms / 1000.0)
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(export, ensure_ascii=False, indent=2)
                     + "\n")
        print(f"{args.out_json}: {len(export['schedule'])} schedule "
              f"entries, {len(export['frames'])} frames @ {args.fps}fps")
    if args.out_csv:
        write_blender_csv(timeline, args.out_csv, fps=args.fps,
                          start_frame=args.start_frame,
                          offset_s=args.offset_ms / 1000.0)
        print(f"{args.out_csv}: per-frame CSV written")
    if not args.out_json and not args.out_csv:
        print(json.dumps(export, ensure_ascii=False, indent=2))
    print("required variants: "
          + (", ".join(export["required_variants"]) or "(none)"))
    print("audio_verified: false -- schedule plumbing only, no real "
          "take reviewed yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
