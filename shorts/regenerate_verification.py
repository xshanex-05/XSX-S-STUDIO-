#!/usr/bin/env python3
"""Regenerate shorts verification records from the actual local videos.

The rendered MP4s are local-only (not in this repo). Historical records
under docs/shorts-records/ drifted from them:

- batch2 top-level ``placeholder_heroes`` was [] while variants 07-10
  carry ``hero_placeholder: true`` (audit 2026-12-30 finding 3);
- batch3 record said ``batch: 2`` and named ``xsx-b2-*`` files while
  the local files are ``xsx-b3-*`` (finding 4);
- batch4/6/7 records predated the held-frame re-render, so sizes and
  hashes described the frozen-tail encodes (finding 5);
- batch1 had no record at all and batch5 (hero only, no shorts) had
  no record stating that (finding 6).

This script re-measures every local MP4 (ffprobe incl. the *video*
stream duration/frame count, SHA256, size, final loudness via ffmpeg
loudnorm analysis) and rewrites docs/shorts-records/batch<N>/
verification.json. Creative metadata (hook, hero, caption, sound,
loudnorm_pre, ...) is preserved from the prior record matched by
variant id, with batch identifiers corrected to the batch being
regenerated. Measured fields always come from the file on disk, never
from the prior record. Nothing here grants editorial approval:
``publish_ready`` stays false for every batch.

Usage:
    python3 shorts/regenerate_verification.py [--batches 1,2,3,4,5,6,7]
        [--output-root DIR] [--records-root DIR] [--check]

--check writes nothing and exits 1 if any record differs from what
regeneration would produce (or a batch directory is missing).
"""
from __future__ import annotations

import argparse
import ast
import copy
import datetime
import hashlib
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = (
    Path.home()
    / "workspace/your_files/xsx-studio-part1/xsx_studio/shorts/output"
)
DEFAULT_RECORDS_ROOT = REPO / "docs" / "shorts-records"

TARGET = {"lufs": -14.0, "true_peak_max": -1.5,
          "resolution": [1080, 1920], "fps": 30}
SAFE_AREA = {"left": 64, "right_rail": 196, "top": 214, "bottom_ui": 470}

# Fields re-measured from the file on disk; never preserved.
MEASURED_FIELDS = {
    "file", "poster", "size_bytes", "sha256", "duration",
    "video_duration", "video_frames", "loudnorm_final", "checks",
    "pass_all", "pass_video", "pass_loudnorm", "ffprobe",
}

BATCH_NOTES = {
    1: "Re-cut existing segments (template proof); 01 loops a 2 s shot "
       "and its audio track is silent (loudnorm -inf, recorded null). "
       "Loudnorm was single-pass at build time; loudnorm_final here is "
       "measured from the finished files during regeneration and "
       "several variants miss the -14 LUFS / -1.5 dBTP target.",
    2: "Variants 07-10 use placeholder heroes (reused Story B/C "
       "segments) and must not be published as-is.",
    3: "Real heroes replace the batch2 placeholders; heroes still "
       "loop inside the 6 s cuts.",
    4: "Single proof short (face v3 + front-3/4 kite).",
    5: "No shorts: blender/hero_batch5.py hero only. There is no "
       "make_batch5.py and no batch5 output folder, so there is "
       "nothing to verify, approve, or publish.",
    6: "character_v4 kite hero, skyline detail; 4 s action plus held "
       "end-frame push-in per variant.",
    7: "character_v6 kite hero; 4 s action plus held end-frame "
       "push-in per variant.",
}


def video_stream_ok(probe: dict, dur: float, fps: int = 30):
    """(ok, video_duration, nb_frames) from the VIDEO stream alone.

    Format duration is satisfied by the audio track, so it must never
    be the only duration check (freeze defect, audit 2026-12-30 #5).
    """
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    vdur = float(vs.get("duration") or 0)
    frames = int(vs.get("nb_frames") or 0)
    ok = abs(vdur - dur) < 0.15 and frames >= int(round(dur * fps)) - 1
    return ok, vdur, frames


def fix_identifiers(value, batch: int):
    """Correct xsx-b<N>- identifiers to the batch being regenerated.

    The batch3 record was copied from the batch2 template and named
    xsx-b2-* file/poster/wav names for xsx-b3-* files on disk.
    """
    if isinstance(value, str):
        return re.sub(r"xsx-b\d+-", f"xsx-b{batch}-", value)
    if isinstance(value, list):
        return [fix_identifiers(v, batch) for v in value]
    if isinstance(value, dict):
        return {k: fix_identifiers(v, batch) for k, v in value.items()}
    return value


def placeholder_summary(variants: list[dict]):
    """(placeholder_heroes, placeholder_variants) from final records.

    Derived from the merged variant list, never from a selected
    subset, so placeholders cannot be cleared by a partial rebuild.
    """
    heroes = sorted({v["hero"] for v in variants
                     if v.get("hero_placeholder") and v.get("hero")})
    ids = [v["id"] for v in variants if v.get("hero_placeholder")]
    return heroes, ids


def ffprobe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {r.stderr[-600:]}")
    probe = json.loads(r.stdout)
    # Do not record the local absolute path in the repo record.
    if "format" in probe:
        probe["format"]["filename"] = path.name
    return probe


def loudnorm_measure(path: Path) -> dict:
    r = subprocess.run(
        ["ffmpeg", "-i", str(path), "-vn", "-af",
         f"loudnorm=I={TARGET['lufs']}:TP={TARGET['true_peak_max']}"
         ":LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        raise RuntimeError(
            f"loudnorm measure failed for {path}: {r.stderr[-600:]}")
    raw = json.loads(m[-1])
    # Silent audio measures -inf; record null (strict JSON), not Infinity.
    return {k: (float(raw[k]) if float(raw[k]) not in (float("inf"),
            float("-inf")) else None)
            for k in ("input_i", "input_tp", "input_lra")}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def script_config(batch: int) -> dict[str, dict]:
    """Variant config parsed (not executed) from the batch script.

    Fills creative metadata a prior record lacks (batch1 had no
    record; the batch4 record has no hook/sound). Literal dicts only.
    """
    name = "make_batch.py" if batch == 1 else f"make_batch{batch}.py"
    path = REPO / "shorts" / name
    if not path.exists():
        return {}
    tree = ast.parse(path.read_text())
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        target = getattr(node.targets[0], "id", None)
        if target in ("BATCH", "VARIANTS", "VARIANT"):
            try:
                value = _eval_literal(node.value)
            except (ValueError, SyntaxError):
                return {}
            variants = value if isinstance(value, list) else [value]
            return {v["id"]: json.loads(json.dumps(v)) for v in variants}
    return {}


def _eval_literal(node):
    """ast.literal_eval plus dict(...) calls (batch1/4 config style)."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "dict":
        return {kw.arg: _eval_literal(kw.value) for kw in node.keywords}
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval_literal(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        return {_eval_literal(k): _eval_literal(v)
                for k, v in zip(node.keys, node.values)}
    return ast.literal_eval(node)


def variant_id(batch: int, filename: str) -> str:
    stem = Path(filename).stem
    for prefix in (f"xsx-b{batch}-", "xsx-short-"):
        if stem.startswith(prefix):
            return stem[len(prefix):]
    return stem


def prior_variants(batch: int, batch_dir: Path,
                   records_root: Path) -> dict[str, dict]:
    """Prior creative metadata by variant id.

    The local output record wins over the repo copy (it is the one the
    build script last wrote, e.g. batch4/6/7 after the re-render);
    the repo copy fills any variant the local record lacks.
    """
    merged: dict[str, dict] = {}
    for path in (records_root / f"batch{batch}" / "verification.json",
                 batch_dir / "verification.json"):
        if not path.exists():
            continue
        doc = json.loads(path.read_text())
        variants = doc.get("variants") or [doc]
        for v in variants:
            if v.get("id"):
                merged[v["id"]] = v
    return merged


def measure_variant(batch: int, path: Path, prior: dict | None,
                    config: dict | None) -> dict:
    probe = ffprobe(path)
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    aus = next((s for s in probe["streams"]
                if s["codec_type"] == "audio"), None)
    fmt_dur = float(probe["format"]["duration"])

    rec: dict = {}
    if prior:
        for k, v in prior.items():
            if k not in MEASURED_FIELDS and k != "id":
                rec[k] = fix_identifiers(copy.deepcopy(v), batch)
    if config:
        if batch == 1:  # no prior record; config is the creative record
            rec.update(
                src=config["src"], src_start=config["start"],
                hook=config["hook"], sub=config["sub"],
                out_dur=float(config["dur"]),
                loop=bool(config.get("loop")), reused_segment=True,
                hero_placeholder=False)
        else:  # fill only what the prior record lacks
            for k, v in config.items():
                if k != "id" and k not in rec:
                    rec[k] = v
    rec["id"] = variant_id(batch, path.name)

    expected = float(rec.get("out_dur") or rec.get("duration")
                     or (config or {}).get("dur") or 6.0)
    rec["out_dur"] = expected
    video_ok, video_dur, video_frames = video_stream_ok(probe, expected)
    final = loudnorm_measure(path)
    fps = float(Fraction(vs["avg_frame_rate"]))
    checks = {
        "resolution": [vs["width"], vs["height"]] == TARGET["resolution"],
        "fps": abs(fps - TARGET["fps"]) < 0.1,
        "duration": abs(fmt_dur - expected) < 0.15,
        "video_duration": abs(video_dur - expected) < 0.15,
        "video_frames": video_frames >= int(round(expected * 30)) - 1,
        "audio": bool(aus) and aus["codec_name"] == "aac"
                 and int(aus["sample_rate"]) == 48000
                 and aus["channels"] == 2,
        "audio_present": final["input_i"] is not None,
        "loudness": final["input_i"] is not None
                    and abs(final["input_i"] - TARGET["lufs"]) <= 1.0,
        "true_peak": final["input_tp"] is not None
                     and final["input_tp"] <= TARGET["true_peak_max"],
    }
    poster = path.with_name(path.stem + "-poster.png")
    digest = sha256_of(path)
    if prior and prior.get("sha256") and prior["sha256"] != digest:
        # Prior encode measurements describe a different file now.
        rec.pop("loudnorm_pre", None)
        rec.pop("loudnorm_corrected", None)
    rec.update(
        file=path.name,
        poster=poster.name if poster.exists() else None,
        duration=fmt_dur,
        video_duration=video_dur,
        video_frames=video_frames,
        loudnorm_final=final,
        size_bytes=path.stat().st_size,
        sha256=digest,
        checks=checks,
        pass_all=all(checks.values()) and video_ok,
        ffprobe=probe,
    )
    # Stable, readable key order: id/file first, ffprobe last.
    ordered = {"id": rec.pop("id"), "file": rec.pop("file")}
    ordered.update({k: rec[k] for k in sorted(rec) if k != "ffprobe"})
    ordered["ffprobe"] = rec["ffprobe"]
    return ordered


def regenerate_batch(batch: int, output_root: Path,
                     records_root: Path, date: str) -> dict:
    batch_dir = output_root if batch == 1 else output_root / f"batch{batch}"
    pattern = "xsx-short-*.mp4" if batch == 1 else f"xsx-b{batch}-*.mp4"
    files = sorted(batch_dir.glob(pattern)) if batch_dir.exists() else []

    doc: dict = {
        "batch": batch,
        "status": "measured_from_local_videos" if files else "no_shorts",
        "editorial_approval": "none_recorded",
        "publish_ready": False,
        "regenerated": date,
        "regenerated_from": (
            "local shorts/output MP4s (binaries not in repo) via "
            "shorts/regenerate_verification.py: ffprobe video stream, "
            "SHA256, size, loudnorm analysis of the finished files"),
        "target": TARGET,
        "safe_area": SAFE_AREA,
        "notes": BATCH_NOTES[batch],
    }
    if not files:
        doc.update(placeholder_heroes=[], placeholder_variants=[],
                   variants=[], all_pass=False)
        return doc

    priors = prior_variants(batch, batch_dir, records_root)
    configs = script_config(batch)
    variants = [
        measure_variant(batch, p, priors.get(variant_id(batch, p.name)),
                        configs.get(variant_id(batch, p.name)))
        for p in files
    ]
    heroes, placeholder_ids = placeholder_summary(variants)
    doc.update(
        placeholder_heroes=heroes,
        placeholder_variants=placeholder_ids,
        variants=variants,
        all_pass=all(v["pass_all"] for v in variants),
    )
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--batches", default="1,2,3,4,5,6,7")
    ap.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    ap.add_argument("--records-root", type=Path,
                    default=DEFAULT_RECORDS_ROOT)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit 1 if records are stale")
    args = ap.parse_args(argv)

    stale = []
    for batch in [int(b) for b in args.batches.split(",") if b.strip()]:
        dest = args.records_root / f"batch{batch}" / "verification.json"
        current = dest.read_text() if dest.exists() else None
        date = args.date
        if args.check and current:
            # A later --check must not report stale on the date alone.
            date = json.loads(current).get("regenerated", date)
        doc = regenerate_batch(batch, args.output_root,
                               args.records_root, date)
        text = json.dumps(doc, indent=2, allow_nan=False) + "\n"
        summary = (
            f"batch{batch}: {len(doc['variants'])} variants, "
            f"all_pass={doc['all_pass']}, "
            f"placeholder_variants={doc['placeholder_variants']}")
        if args.check:
            if current != text:
                stale.append(batch)
                print(summary + "  STALE")
            else:
                print(summary + "  ok")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)
            print(summary + f"  -> {dest}")
        for v in doc["variants"]:
            loud = v["loudnorm_final"]
            i_s = f"{loud['input_i']:.2f}" if loud["input_i"] is not None else "-inf"
            tp_s = f"{loud['input_tp']:.2f}" if loud["input_tp"] is not None else "-inf"
            print(f"  {v['id']:16s} {v['file']:34s} "
                  f"video {v['video_duration']:.3f}s/"
                  f"{v['video_frames']}f  "
                  f"I={i_s} LUFS  TP={tp_s} dBTP  "
                  f"{'PASS' if v['pass_all'] else 'FAIL ' + str([k for k, ok in v['checks'].items() if not ok])}")
    if stale:
        print(f"stale records: {stale}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
