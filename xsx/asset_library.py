"""Asset library: registration, thumbnails, search, placement.

The project manifest (``xsx.project.Asset``) is the interchange
record; this module is the working library a UI drives:

* register / import image, audio, video, font and model files
  (kind auto-detected by extension, sha256 + size recorded,
  image/font/wav metadata probed when the format allows it --
  video/model metadata is honestly just size/extension, no probe
  is faked);
* thumbnails with PIL: real image thumbnails, font specimen
  rendered with the font itself, wav waveform, and clearly
  labelled placeholder tiles for video/model/other (ffmpeg frame
  extraction is used for video only when ffmpeg is on PATH);
* search/filter by text, kind, category and tags; category/tag
  counts for filter UI;
* missing-file warnings, hash verification, duplicate detection,
  and relink search (by file name, hash-verified when a checksum
  is recorded);
* placement into scene/timeline *data* (plain dicts the desktop,
  Android companion and Blender ``asset.import`` command consume);
* persistence as a versioned JSON library file with a content
  hash, plus ``to_project_assets()`` for the project manifest.

Paths are stored relative to the library root when the file lives
inside it (portable projects), absolute otherwise (external
reference, relinkable).  Nothing here imports Blender.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from .errors import ValidationError, content_hash, require_name

FORMAT = "xsx-asset-library"
FORMAT_VERSION = 1
ASSET_KINDS = ("image", "audio", "video", "font", "model", "other")
_KIND_BY_EXT = {}
for _kind, _exts in (
        ("image", (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
                   ".tif", ".tiff", ".exr", ".hdr")),
        ("audio", (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac")),
        ("video", (".mp4", ".mov", ".mkv", ".webm", ".avi")),
        ("font", (".ttf", ".otf", ".woff", ".woff2")),
        ("model", (".obj", ".fbx", ".gltf", ".glb", ".blend", ".stl",
                   ".ply", ".usd", ".usdz"))):
    for _ext in _exts:
        _KIND_BY_EXT[_ext] = _kind
# Library kind -> xsx.project.Asset kind.
_PROJECT_KIND = {"image": "image", "audio": "audio", "video": "video",
                 "font": "font", "model": "mesh", "other": "other"}
_TILE_COLORS = {"image": (38, 92, 140), "audio": (32, 120, 92),
                "video": (128, 52, 96), "font": (92, 72, 160),
                "model": (160, 96, 32), "other": (80, 84, 92)}
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def detect_kind(path: Union[str, Path]) -> str:
    return _KIND_BY_EXT.get(Path(path).suffix.lower(), "other")


def file_sha256(path: Union[str, Path]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _slug(text: str) -> str:
    return _SAFE.sub("_", text.strip()).strip("_").lower() or "asset"


def _clean_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = tags.split(",")
    out = []
    for tag in tags:
        tag = str(tag).strip().lower()
        if tag and tag not in out:
            out.append(tag)
    return out


@dataclass
class AssetRecord:
    id: str
    name: str
    kind: str
    path: str                       # relative to root, or absolute
    category: str = "Assets"
    tags: list[str] = field(default_factory=list)
    sha256: Optional[str] = None
    size_bytes: Optional[int] = None
    thumbnail: Optional[str] = None  # relative to root
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "asset id")
        self.name = require_name(self.name, "asset name")
        if self.kind not in ASSET_KINDS:
            raise ValidationError(
                f"asset kind must be one of {ASSET_KINDS}, "
                f"got {self.kind!r}")
        self.path = require_name(self.path, "asset path")
        self.category = require_name(self.category, "asset category")
        self.tags = _clean_tags(self.tags)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind,
                "path": self.path, "category": self.category,
                "tags": list(self.tags), "sha256": self.sha256,
                "size_bytes": self.size_bytes,
                "thumbnail": self.thumbnail,
                "metadata": dict(self.metadata)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AssetRecord":
        if not isinstance(data, dict) or "id" not in data \
                or "path" not in data:
            raise ValidationError("asset record needs id and path")
        return cls(
            id=data["id"], name=data.get("name") or data["id"],
            kind=data.get("kind") or detect_kind(data["path"]),
            path=data["path"],
            category=data.get("category") or "Assets",
            tags=data.get("tags") or [],
            sha256=data.get("sha256"),
            size_bytes=data.get("size_bytes"),
            thumbnail=data.get("thumbnail"),
            metadata=dict(data.get("metadata") or {}))


def _probe_metadata(path: Path, kind: str) -> dict[str, Any]:
    """Best-effort real metadata; absent keys mean not probed."""
    meta: dict[str, Any] = {"extension": path.suffix.lower()}
    try:
        if kind == "image":
            from PIL import Image
            with Image.open(path) as image:
                meta.update(width=image.width, height=image.height,
                            mode=image.mode, format=image.format)
        elif kind == "font":
            from PIL import ImageFont
            font = ImageFont.truetype(str(path), 24)
            family, style = font.getname()
            meta.update(font_family=family, font_style=style)
        elif kind == "audio" and path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as handle:
                frames = handle.getnframes()
                rate = handle.getframerate()
                meta.update(channels=handle.getnchannels(),
                            sample_rate=rate, frames=frames,
                            duration_seconds=frames / rate if rate
                            else None)
    except Exception as exc:  # corrupt/unsupported: say so, don't fake
        meta["probe_error"] = f"{type(exc).__name__}: {exc}"
    return meta


class AssetLibrary:
    """A rooted collection of AssetRecords (one per project)."""

    def __init__(self, root: Union[str, Path],
                 records: Optional[list[AssetRecord]] = None):
        self.root = Path(root)
        self.records: list[AssetRecord] = list(records or [])
        ids = [r.id for r in self.records]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate asset ids in library")

    # ---------------------------------------------------------- paths
    def resolve(self, record: AssetRecord) -> Path:
        path = Path(record.path)
        return path if path.is_absolute() else self.root / path

    def _stored_path(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.root.resolve()))
        except ValueError:
            return str(path.resolve())

    def get(self, asset_id: str) -> AssetRecord:
        for record in self.records:
            if record.id == asset_id:
                return record
        raise ValidationError(f"unknown asset {asset_id!r}")

    # ---------------------------------------------------- registration
    def register(self, path: Union[str, Path], name: Optional[str] = None,
                 kind: Optional[str] = None, category: str = "Assets",
                 tags: Any = None, asset_id: Optional[str] = None,
                 copy_into_library: bool = False,
                 thumbnail: bool = True) -> AssetRecord:
        """Register an existing file (optionally copying it in).

        Re-registering the same file content returns the existing
        record instead of duplicating it."""
        source = Path(path)
        if not source.is_file():
            raise ValidationError(f"asset file not found: {source}")
        kind = kind or detect_kind(source)
        if kind not in ASSET_KINDS:
            raise ValidationError(f"unknown asset kind {kind!r}")
        digest = file_sha256(source)
        for record in self.records:
            if record.sha256 == digest and self.resolve(record).exists():
                return record
        if copy_into_library:
            dest_dir = self.root / "assets" / kind
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / source.name
            if dest.resolve() != source.resolve():
                if dest.exists() and file_sha256(dest) != digest:
                    dest = dest_dir / (
                        f"{source.stem}-{digest[:8]}{source.suffix}")
                shutil.copyfile(source, dest)
            source = dest
        record = AssetRecord(
            id=asset_id or self._unique_id(name or source.stem),
            name=name or source.stem, kind=kind,
            path=self._stored_path(source), category=category,
            tags=_clean_tags(tags), sha256=digest,
            size_bytes=source.stat().st_size,
            metadata=_probe_metadata(source, kind))
        self.records.append(record)
        if thumbnail:
            self.make_thumbnail(record.id)
        return record

    def import_asset(self, path: Union[str, Path], **kwargs) -> AssetRecord:
        """Copy a file into ``<root>/assets/<kind>/`` and register it."""
        kwargs["copy_into_library"] = True
        return self.register(path, **kwargs)

    def _unique_id(self, base: str) -> str:
        slug = _slug(base)
        candidate, n = slug, 2
        existing = {r.id for r in self.records}
        while candidate in existing:
            candidate = f"{slug}-{n}"
            n += 1
        return candidate

    def remove(self, asset_id: str) -> AssetRecord:
        record = self.get(asset_id)
        self.records.remove(record)
        return record

    def update(self, asset_id: str, name: Optional[str] = None,
               category: Optional[str] = None,
               tags: Any = None) -> AssetRecord:
        record = self.get(asset_id)
        if name is not None:
            record.name = require_name(name, "asset name")
        if category is not None:
            record.category = require_name(category, "asset category")
        if tags is not None:
            record.tags = _clean_tags(tags)
        return record

    # --------------------------------------------------------- search
    def search(self, query: str = "", kind: Optional[str] = None,
               category: Optional[str] = None, tags: Any = None,
               missing_only: bool = False) -> list[AssetRecord]:
        wanted_tags = set(_clean_tags(tags))
        needle = query.strip().lower()
        out = []
        for record in self.records:
            if kind and record.kind != kind:
                continue
            if category and record.category != category:
                continue
            if wanted_tags and not wanted_tags <= set(record.tags):
                continue
            if missing_only and self.resolve(record).exists():
                continue
            if needle:
                haystack = " ".join(
                    [record.id, record.name, record.kind,
                     record.category, record.path]
                    + record.tags).lower()
                if needle not in haystack:
                    continue
            out.append(record)
        return sorted(out, key=lambda r: (r.category, r.name.lower()))

    def categories(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in self.records:
            counts[record.category] = counts.get(record.category, 0) + 1
        return dict(sorted(counts.items()))

    def tags(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in self.records:
            for tag in record.tags:
                counts[tag] = counts.get(tag, 0) + 1
        return dict(sorted(counts.items()))

    # ---------------------------------------------- health / relinking
    def verify(self) -> dict[str, str]:
        """asset id -> ok / missing / hash_mismatch / no_checksum."""
        report = {}
        for record in self.records:
            path = self.resolve(record)
            if not path.is_file():
                report[record.id] = "missing"
            elif not record.sha256:
                report[record.id] = "no_checksum"
            elif file_sha256(path) == record.sha256:
                report[record.id] = "ok"
            else:
                report[record.id] = "hash_mismatch"
        return report

    def warnings(self) -> list[dict[str, str]]:
        """UI-ready warnings: missing, changed, duplicates, no thumb."""
        out = []
        status = self.verify()
        for record in self.records:
            state = status[record.id]
            if state == "missing":
                out.append({"asset_id": record.id, "level": "error",
                            "message": f"{record.name}: file missing "
                                       f"({record.path}); relink or "
                                       f"remove"})
            elif state == "hash_mismatch":
                out.append({"asset_id": record.id, "level": "warning",
                            "message": f"{record.name}: file changed "
                                       f"since registration (sha256 "
                                       f"mismatch)"})
            if not record.thumbnail:
                out.append({"asset_id": record.id, "level": "info",
                            "message": f"{record.name}: no thumbnail"})
        by_hash: dict[str, list[str]] = {}
        for record in self.records:
            if record.sha256:
                by_hash.setdefault(record.sha256, []).append(record.id)
        for digest, ids in sorted(by_hash.items()):
            if len(ids) > 1:
                out.append({"asset_id": ids[0], "level": "info",
                            "message": "duplicate content: "
                                       + ", ".join(ids)})
        return out

    def relink(self, search_dirs: list[Union[str, Path]]
               ) -> dict[str, Any]:
        """Find missing files by name under ``search_dirs``.

        A candidate whose sha256 matches the record wins outright;
        a single name match relinks; several unmatched candidates
        are reported ambiguous and left alone."""
        report: dict[str, Any] = {"relinked": [], "missing": [],
                                  "ambiguous": {}}
        for record in self.records:
            if self.resolve(record).is_file():
                continue
            filename = Path(record.path).name
            candidates = []
            for directory in search_dirs:
                base = Path(directory)
                if base.is_dir():
                    candidates += [p for p in base.rglob(filename)
                                   if p.is_file()]
            chosen = None
            if record.sha256:
                chosen = next(
                    (p for p in candidates
                     if file_sha256(p) == record.sha256), None)
            if chosen is None and len(candidates) == 1:
                chosen = candidates[0]
            if chosen is not None:
                record.path = self._stored_path(chosen)
                record.size_bytes = chosen.stat().st_size
                if not record.sha256:
                    record.sha256 = file_sha256(chosen)
                report["relinked"].append(record.id)
            elif candidates:
                report["ambiguous"][record.id] = [
                    str(p) for p in candidates]
            else:
                report["missing"].append(record.id)
        return report

    # ----------------------------------------------------- thumbnails
    def make_thumbnail(self, asset_id: str, size: int = 256) -> Path:
        """Generate (or regenerate) the record's PNG thumbnail.

        Real pixels for images, the font itself for fonts, a
        waveform for wav audio, an ffmpeg frame for video when
        ffmpeg exists; otherwise a labelled placeholder tile that
        says what it is.  ``metadata['thumbnail_kind']`` records
        which one was produced -- placeholders are never passed
        off as frames/renders."""
        from PIL import Image, ImageDraw, ImageFont

        record = self.get(asset_id)
        source = self.resolve(record)
        thumb_dir = self.root / "thumbnails"
        thumb_dir.mkdir(parents=True, exist_ok=True)
        dest = thumb_dir / f"{_slug(record.id)}.png"
        kind = "placeholder"
        image = None
        if source.is_file() and record.kind == "image":
            try:
                with Image.open(source) as opened:
                    image = opened.convert("RGBA")
                image.thumbnail((size, size))
                canvas = Image.new("RGBA", (size, size), (24, 26, 32, 255))
                canvas.alpha_composite(
                    image, ((size - image.width) // 2,
                            (size - image.height) // 2))
                image, kind = canvas, "image"
            except Exception:
                image = None
        if image is None and source.is_file() \
                and record.kind == "video" and shutil.which("ffmpeg"):
            frame = thumb_dir / f".{_slug(record.id)}-frame.png"
            result = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(source),
                 "-frames:v", "1", str(frame)],
                capture_output=True, timeout=60)
            if result.returncode == 0 and frame.exists():
                try:
                    with Image.open(frame) as opened:
                        image = opened.convert("RGBA")
                    image.thumbnail((size, size))
                    kind = "video_frame"
                except Exception:
                    image = None
                frame.unlink(missing_ok=True)
        if image is None:
            image = Image.new("RGBA", (size, size),
                              _TILE_COLORS[record.kind] + (255,))
            draw = ImageDraw.Draw(image)
            label = record.kind.upper()
            specimen = None
            if source.is_file() and record.kind == "font":
                try:
                    specimen = ImageFont.truetype(str(source), size // 3)
                    kind = "font_specimen"
                except Exception:
                    specimen = None
            if specimen is not None:
                draw.text((size // 2, size // 2), "Ag", font=specimen,
                          fill=(255, 255, 255, 255), anchor="mm")
            elif source.is_file() and record.kind == "audio" \
                    and source.suffix.lower() == ".wav":
                kind = "waveform"
                self._draw_waveform(draw, source, size)
            else:
                draw.text((size // 2, size // 2 - 14), label,
                          fill=(255, 255, 255, 255), anchor="mm")
                draw.text((size // 2, size // 2 + 14),
                          Path(record.path).suffix.lower() or "file",
                          fill=(230, 230, 230, 255), anchor="mm")
            draw.text((size // 2, size - 18), record.name[:28],
                      fill=(255, 255, 255, 220), anchor="mm")
        image.save(dest, "PNG")
        record.thumbnail = self._stored_path(dest)
        record.metadata["thumbnail_kind"] = kind
        return dest

    @staticmethod
    def _draw_waveform(draw, source: Path, size: int) -> None:
        try:
            with wave.open(str(source), "rb") as handle:
                frames = handle.readframes(handle.getnframes())
                width = handle.getsampwidth()
                channels = handle.getnchannels()
            if width != 2 or not frames:
                raise ValueError("unsupported wav")
            import struct
            samples = struct.unpack(
                "<%dh" % (len(frames) // 2), frames)
            mono = samples[::channels] or samples
            step = max(1, len(mono) // size)
            mid = size // 2
            for x in range(size):
                chunk = mono[x * step:(x + 1) * step] or (0,)
                peak = max(abs(s) for s in chunk) / 32768.0
                half = max(1, int(peak * (size // 2 - 24)))
                draw.line([(x, mid - half), (x, mid + half)],
                          fill=(255, 255, 255, 255))
        except Exception:
            draw.text((size // 2, size // 2), "AUDIO",
                      fill=(255, 255, 255, 255), anchor="mm")

    # ------------------------------------------------------ placement
    def place_into_scene(self, asset_id: str,
                         scene_data: Optional[dict] = None,
                         location: Any = (0, 0, 0),
                         rotation_euler: Any = (0, 0, 0),
                         scale: Any = (1, 1, 1),
                         collection: Optional[str] = None,
                         text: Optional[str] = None) -> dict[str, Any]:
        """Placement dict for a scene; appended to
        ``scene_data['placements']`` when a scene dict is given.
        Audio/video belong on the timeline (place_into_timeline)."""
        record = self.get(asset_id)
        if record.kind in ("audio", "video"):
            raise ValidationError(
                f"{record.kind} asset {asset_id!r} goes on the "
                f"timeline: use place_into_timeline")
        placement = {
            "asset_id": record.id, "name": record.name,
            "kind": record.kind, "path": record.path,
            "location": [float(v) for v in location],
            "rotation_euler": [float(v) for v in rotation_euler],
            "scale": [float(v) for v in scale],
            "collection": collection or record.category,
        }
        if record.kind == "font":
            placement["text"] = text or record.name
        if scene_data is not None:
            scene_data.setdefault("placements", []).append(placement)
        return placement

    def place_into_timeline(self, asset_id: str,
                            timeline_data: Optional[dict] = None,
                            frame_start: int = 1, channel: int = 1,
                            duration_frames: Optional[int] = None
                            ) -> dict[str, Any]:
        """Clip dict for audio/video; appended to
        ``timeline_data['clips']`` when given."""
        record = self.get(asset_id)
        if record.kind not in ("audio", "video"):
            raise ValidationError(
                f"{record.kind} asset {asset_id!r} goes in the "
                f"scene: use place_into_scene")
        if isinstance(frame_start, bool) \
                or not isinstance(frame_start, int) or frame_start < 0:
            raise ValidationError("frame_start must be an int >= 0")
        if isinstance(channel, bool) or not isinstance(channel, int) \
                or not 1 <= channel <= 128:
            raise ValidationError("channel must be an int in 1..128")
        clip = {"asset_id": record.id, "name": record.name,
                "kind": record.kind, "path": record.path,
                "frame_start": frame_start, "channel": channel,
                "duration_frames": duration_frames}
        if timeline_data is not None:
            timeline_data.setdefault("clips", []).append(clip)
        return clip

    # ---------------------------------------------------- persistence
    def to_dict(self) -> dict[str, Any]:
        data = {"format": FORMAT, "version": FORMAT_VERSION,
                "records": [r.to_dict() for r in self.records]}
        data["content_hash"] = content_hash(data)
        return data

    @classmethod
    def from_dict(cls, root: Union[str, Path],
                  data: dict[str, Any]) -> "AssetLibrary":
        if not isinstance(data, dict) or data.get("format") != FORMAT \
                or data.get("version") != FORMAT_VERSION:
            raise ValidationError(f"not a {FORMAT} v{FORMAT_VERSION} file")
        recorded = data.get("content_hash")
        actual = content_hash(
            {k: v for k, v in data.items() if k != "content_hash"})
        if recorded != actual:
            raise ValidationError(
                "asset library hash mismatch; the file was edited "
                "or corrupted outside the studio")
        return cls(root, [AssetRecord.from_dict(r)
                          for r in data.get("records", [])])

    def save(self, path: Optional[Union[str, Path]] = None) -> Path:
        path = Path(path) if path else self.root / "asset_library.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), sort_keys=True,
                                  indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, root: Union[str, Path],
             path: Optional[Union[str, Path]] = None) -> "AssetLibrary":
        path = Path(path) if path else Path(root) / "asset_library.json"
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(
                f"cannot read asset library {path}: {exc}") from exc
        return cls.from_dict(root, data)

    def to_project_assets(self) -> list[dict[str, Any]]:
        """Records as xsx.project.Asset dicts (manifest interchange).
        External (absolute) paths are kept in metadata because the
        manifest requires project-relative paths."""
        out = []
        for record in self.records:
            relative = not os.path.isabs(record.path)
            out.append({
                "id": record.id,
                "kind": _PROJECT_KIND[record.kind],
                "path": record.path if relative
                        else f"external/{Path(record.path).name}",
                "sha256": record.sha256,
                "metadata": {
                    "name": record.name, "category": record.category,
                    "tags": list(record.tags),
                    "thumbnail": record.thumbnail,
                    "library_kind": record.kind,
                    **({} if relative
                       else {"external_path": record.path}),
                    **record.metadata,
                }})
        return out


__all__ = ["FORMAT", "FORMAT_VERSION", "ASSET_KINDS", "AssetRecord",
           "AssetLibrary", "detect_kind", "file_sha256"]
