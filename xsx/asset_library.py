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

import base64, importlib.util, math, struct, uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape
from xml.sax.saxutils import quoteattr as _xml_quoteattr
from typing import Iterable, Sequence
from .errors import ValidationError, content_hash, require_name

FORMAT = "xsx-asset-library"
FORMAT_VERSION = 1
ASSET_KINDS = ("image", "audio", "video", "font", "model", "other", "vector", "data", "mesh")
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
                 "font": "font", "model": "mesh", "other": "other", "vector": "image", "data": "other", "mesh": "mesh"}
_TILE_COLORS = {"image": (38, 92, 140), "audio": (32, 120, 92),
                "video": (128, 52, 96), "font": (92, 72, 160),
                "model": (160, 96, 32), "other": (80, 84, 92), "data": (80, 84, 92), "vector": (38, 92, 140), "mesh": (160, 96, 32)}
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
    scope: str = "local"
    version: int = 1
    dependencies: tuple = ()
    versions: list = field(default_factory=list)
    imported_at: str = ""
    updated_at: str = ""

    @property
    def missing(self) -> bool:
        return not Path(self.path).is_file()

    @property
    def size(self) -> int:
        return self.size_bytes or 0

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
                "metadata": dict(self.metadata), "scope": self.scope, "version": self.version, "dependencies": list(self.dependencies), "versions": self.versions, "imported_at": self.imported_at, "updated_at": self.updated_at}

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
            metadata=dict(data.get("metadata") or {}), scope=data.get("scope","local"), version=data.get("version",1), dependencies=tuple(data.get("dependencies") or ()), versions=list(data.get("versions") or []), imported_at=data.get("imported_at",""), updated_at=data.get("updated_at",""))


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


class _ProductionLibrary:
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



import uuid as _uuid
from datetime import datetime as _dt, timezone as _tz

def _now() -> str:
    return _dt.now(_tz.utc).isoformat()

_V1_KIND = {".svg":"vector",".obj":"model",".gltf":"model",".glb":"model",".json":"data",".txt":"data",".otio":"data"}

class AssetLibrary(_ProductionLibrary):
    """Unified library: production register/search/place/persist API
    plus V1 scopes, dependencies, versioning and interchange."""

    def __init__(self, root, global_root=None, autosave=True):
        records = global_root if isinstance(global_root, list) else None
        super().__init__(root, records)
        self.autosave = autosave
        self.root.mkdir(parents=True, exist_ok=True)
        self._global = None
        if global_root is not None and records is None:
            self._global = AssetLibrary(global_root, autosave=autosave)
            for r in self._global.records:
                r.scope = "global"
        if records is None:
            index = self.root / "asset_library.json"
            if index.is_file() and not self.records:
                try:
                    loaded = _ProductionLibrary.load(self.root, index)
                    self.records = loaded.records
                except Exception:
                    pass

    @property
    def roots(self):
        out = {"local": self.root}
        if self._global is not None:
            out["global"] = self._global.root
        return out

    def _all(self):
        return list(self.records) + (list(self._global.records) if self._global else [])

    def _maybe_save(self):
        if self.autosave:
            self.save()
            if self._global is not None:
                self._global.save()

    def get(self, asset_id):
        for r in self._all():
            if r.id == asset_id:
                return r
        raise ValidationError(f"unknown asset {asset_id!r}")

    def import_asset(self, path, name=None, tags=(), category=None,
                     scope="local", copy=True, dependencies=(),
                     metadata=None, **kwargs):
        if scope == "global":
            if self._global is None:
                raise ValueError("no global library root configured")
            rec = self._global.import_asset(path, name=name, tags=tags,
                category=category, copy=copy, dependencies=dependencies,
                metadata=metadata, **kwargs)
            rec.scope = "global"
            return rec
        src = Path(path)
        if not src.is_file():
            raise FileNotFoundError(f"asset file not found: {src}")
        category = category or kwargs.pop("category", None) or "uncategorized"
        kind = _V1_KIND.get(src.suffix.lower(), detect_kind(src))
        if copy:
            dest_dir = self.root / category
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / src.name
            if dest.resolve() != src.resolve():
                if dest.exists() and file_sha256(dest) != file_sha256(src):
                    dest = dest_dir / f"{src.stem}-{file_sha256(src)[:8]}{src.suffix}"
                shutil.copyfile(src, dest)
            stored = dest
        else:
            stored = src
        rec = AssetRecord(
            id=self._unique_id(name or src.stem), name=name or src.stem,
            kind=kind, path=str(stored), category=category,
            tags=_clean_tags(tags), sha256=file_sha256(stored),
            size_bytes=stored.stat().st_size,
            metadata={**_probe_metadata(stored, kind if kind in ASSET_KINDS else "other"), **(metadata or {})},
            scope="local", dependencies=tuple(dependencies),
            imported_at=_now(), updated_at=_now())
        rec.versions = [{"version": 1, "path": str(stored), "sha256": rec.sha256}]
        self.records.append(rec)
        try:
            self.make_thumbnail(rec.id)
        except Exception:
            pass
        self._maybe_save()
        return rec

    def search(self, query="", kind=None, category=None, tags=None, missing_only=False):
        # search local + global, local first
        out = super().search(query, kind=kind, category=category, tags=tags, missing_only=missing_only)
        if self._global is not None:
            seen = {r.id for r in out}
            out += [r for r in self._global.search(query, kind=kind, category=category, tags=tags, missing_only=missing_only) if r.id not in seen]
        return out

    def all_tags(self):
        counts = self.tags()
        if self._global is not None:
            for t in self._global.tags():
                counts[t] = counts.get(t, 0) + self._global.tags()[t]
        return sorted(counts)

    def categories(self):
        counts = super().categories()
        if self._global is not None:
            for c, n in self._global.categories().items():
                counts[c] = counts.get(c, 0) + n
        return dict(sorted(counts.items()))

    def list_assets(self, category=None, kind=None, scope=None):
        recs = self._all()
        if scope:
            recs = [r for r in recs if r.scope == scope]
        if category:
            recs = [r for r in recs if r.category == category]
        if kind:
            recs = [r for r in recs if r.kind == kind]
        return recs

    def add_tags(self, asset_id, tags):
        r = self.get(asset_id); r.tags = _clean_tags(list(r.tags) + list(tags)); self._maybe_save(); return r

    def remove_tags(self, asset_id, tags):
        r = self.get(asset_id); drop = set(_clean_tags(tags))
        r.tags = [t for t in r.tags if t not in drop]; self._maybe_save(); return r

    def set_category(self, asset_id, category):
        r = self.get(asset_id); r.category = category; self._maybe_save(); return r

    def get_by_name(self, name, scope=None):
        for r in self._all():
            if r.name == name and (scope is None or r.scope == scope):
                return r
        raise ValidationError(f"unknown asset name {name!r}")

    def promote_to_global(self, asset_id):
        if self._global is None:
            raise ValueError("no global library root configured")
        src = self.get(asset_id)
        rec = self._global.import_asset(self.resolve(src) if not Path(src.path).is_absolute() else src.path,
            name=src.name, tags=src.tags, category=src.category)
        rec.scope = "global"
        if rec.id in {r.id for r in self.records}:
            rec.id = rec.id + "-global"
        self._maybe_save()
        return rec

    def thumbnail(self, asset_id, size=(128, 128)):
        r = self.get(asset_id)
        path = Path(r.path) if Path(r.path).is_absolute() else self.root / r.path
        if not path.is_file():
            raise FileNotFoundError(f"asset file missing: {path}")
        from PIL import Image
        w, h = size if isinstance(size, tuple) else (size, size)
        thumb_dir = (self._global.root if r.scope == "global" and self._global else self.root) / ".thumbnails"
        thumb_dir.mkdir(parents=True, exist_ok=True)
        out = thumb_dir / f"{r.id}-{w}x{h}.png"
        if out.is_file():
            return out
        if r.kind == "image":
            with Image.open(path) as im:
                im = im.convert("RGBA"); im.thumbnail((w, h))
                canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                canvas.alpha_composite(im, ((w - im.width)//2, (h - im.height)//2))
                canvas.save(out)
        else:
            # reuse production thumbnail rendering at requested size
            lib = self._global if r.scope == "global" and self._global else self
            made = lib.make_thumbnail(r.id, size=max(w, h))
            with Image.open(made) as im:
                im.convert("RGBA").resize((w, h)).save(out)
        return out

    def find_duplicates(self):
        by_hash = {}
        for r in self._all():
            if r.sha256:
                by_hash.setdefault(r.sha256, []).append(r)
        return [g for g in by_hash.values() if len(g) > 1]

    def verify_hash(self, asset_id):
        r = self.get(asset_id)
        p = Path(r.path) if Path(r.path).is_absolute() else self.root / r.path
        return p.is_file() and file_sha256(p) == r.sha256

    def check_missing(self):
        return [r for r in self._all() if not (Path(r.path) if Path(r.path).is_absolute() else self.root / r.path).is_file()]

    def search_relink(self, asset_id, directory):
        r = self.get(asset_id)
        for cand in Path(directory).rglob(Path(r.path).name):
            if file_sha256(cand) == r.sha256:
                r.path = str(cand); self._maybe_save(); return r
        return None

    def relink(self, *args, verify_hash=False):
        if len(args) == 1 and isinstance(args[0], (list, tuple)):
            return super().relink(list(args[0]))
        asset_id, new_path = args
        r = self.get(asset_id)
        if verify_hash and file_sha256(new_path) != r.sha256:
            raise ValueError("relink hash mismatch")
        r.path = str(new_path); self._maybe_save(); return r

    def dependencies_of(self, asset_id):
        return [self.get(d) for d in self.get(asset_id).dependencies]

    def dependents_of(self, asset_id):
        return [r for r in self._all() if asset_id in r.dependencies]

    def add_dependency(self, asset_id, dependency_id):
        # cycle check
        stack, seen = [dependency_id], set()
        while stack:
            cur = stack.pop()
            if cur == asset_id:
                raise ValueError("dependency cycle")
            if cur in seen: continue
            seen.add(cur); stack.extend(self.get(cur).dependencies)
        r = self.get(asset_id)
        r.dependencies = tuple(dict.fromkeys(list(r.dependencies) + [dependency_id]))
        self._maybe_save(); return r

    def remove_asset(self, asset_id):
        if self.dependents_of(asset_id):
            raise ValueError("asset is depended on")
        r = self.get(asset_id)
        (self._global.records if r.scope == "global" and self._global else self.records).remove(r)
        self._maybe_save(); return r

    def missing_dependencies(self):
        ids = {r.id for r in self._all()}
        return [d for r in self._all() for d in r.dependencies if d not in ids]

    def update_asset(self, asset_id, new_path):
        r = self.get(asset_id)
        src = Path(new_path)
        dest = Path(r.path) if Path(r.path).is_absolute() else self.root / r.path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():
            archive = self.root / ".versions" / f"{r.id}-v{r.version}{dest.suffix}"
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dest, archive)
            for v in r.versions:
                if v["version"] == r.version:
                    v["path"] = str(archive)
        if dest.resolve() != src.resolve():
            shutil.copyfile(src, dest)
        r.version += 1; r.sha256 = file_sha256(dest); r.size_bytes = dest.stat().st_size
        r.updated_at = _now()
        r.versions.append({"version": r.version, "path": str(dest), "sha256": r.sha256})
        self._maybe_save(); return r

    def version_history(self, asset_id):
        return list(self.get(asset_id).versions)

    def rollback(self, asset_id, version):
        r = self.get(asset_id)
        entry = next((v for v in r.versions if v["version"] == version), None)
        if entry is None:
            raise ValueError(f"unknown version {version}")
        # archived content: only hash recorded for v1 in-place; restore by
        # recording a new version pointing at the archived path if present
        archived = Path(entry["path"])
        dest = Path(r.path) if Path(r.path).is_absolute() else self.root / r.path
        if archived.is_file() and archived.resolve() != dest.resolve():
            shutil.copyfile(archived, dest)
        r.version += 1; r.sha256 = entry["sha256"]; r.updated_at = _now()
        r.versions.append({"version": r.version, "path": entry["path"], "sha256": entry["sha256"]})
        self._maybe_save(); return r


@dataclass
class Mesh:
    """Triangle/polygon mesh: vertices, faces, optional uv/normals."""

    vertices: list = field(default_factory=list)      # [(x, y, z), ...]
    faces: list = field(default_factory=list)          # [(i, j, k, ...)]
    uvs: list = field(default_factory=list)            # [(u, v), ...]
    normals: list = field(default_factory=list)        # [(x, y, z), ...]
    face_uvs: list = field(default_factory=list)       # parallel to faces
    face_normals: list = field(default_factory=list)   # parallel to faces
    name: str = "mesh"
    material: Optional[str] = None

    def triangulated_faces(self) -> list[tuple[int, int, int]]:
        tris = []
        for face in self.faces:
            for i in range(1, len(face) - 1):
                tris.append((face[0], face[i], face[i + 1]))
        return tris

    def bounds(self) -> tuple[tuple, tuple]:
        if not self.vertices:
            return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        lo = tuple(min(v[i] for v in self.vertices) for i in range(3))
        hi = tuple(max(v[i] for v in self.vertices) for i in range(3))
        return lo, hi


def read_obj(path) -> Mesh:
    mesh = Mesh(name=Path(path).stem)
    for raw in Path(path).read_text(encoding="utf-8",
                                    errors="replace").splitlines():
        parts = raw.strip().split()
        if not parts or parts[0].startswith("#"):
            continue
        tag, args = parts[0], parts[1:]
        if tag == "v" and len(args) >= 3:
            mesh.vertices.append(tuple(float(a) for a in args[:3]))
        elif tag == "vt" and len(args) >= 2:
            mesh.uvs.append(tuple(float(a) for a in args[:2]))
        elif tag == "vn" and len(args) >= 3:
            mesh.normals.append(tuple(float(a) for a in args[:3]))
        elif tag == "o" and args:
            mesh.name = args[0]
        elif tag == "usemtl" and args:
            mesh.material = args[0]
        elif tag == "f" and len(args) >= 3:
            face, face_uv, face_n = [], [], []
            for token in args:
                bits = token.split("/")

                def resolve(value, count):
                    idx = int(value)
                    return idx - 1 if idx > 0 else count + idx
                face.append(resolve(bits[0], len(mesh.vertices)))
                if len(bits) > 1 and bits[1]:
                    face_uv.append(resolve(bits[1], len(mesh.uvs)))
                if len(bits) > 2 and bits[2]:
                    face_n.append(resolve(bits[2], len(mesh.normals)))
            mesh.faces.append(tuple(face))
            if len(face_uv) == len(face):
                mesh.face_uvs.append(tuple(face_uv))
            if len(face_n) == len(face):
                mesh.face_normals.append(tuple(face_n))
    return mesh


def write_obj(mesh: Mesh, path) -> Path:
    lines = [f"# XSX Studio OBJ export", f"o {mesh.name}"]
    if mesh.material:
        lines.append(f"usemtl {mesh.material}")
    lines += [f"v {x!r} {y!r} {z!r}" for x, y, z in mesh.vertices]
    lines += [f"vt {u!r} {v!r}" for u, v in mesh.uvs]
    lines += [f"vn {x!r} {y!r} {z!r}" for x, y, z in mesh.normals]
    for i, face in enumerate(mesh.faces):
        tokens = []
        for j, vertex in enumerate(face):
            token = str(vertex + 1)
            uv = mesh.face_uvs[i][j] if i < len(mesh.face_uvs) else None
            normal = (mesh.face_normals[i][j]
                      if i < len(mesh.face_normals) else None)
            if uv is not None or normal is not None:
                token += "/" + ("" if uv is None else str(uv + 1))
                if normal is not None:
                    token += "/" + str(normal + 1)
            tokens.append(token)
        lines.append("f " + " ".join(tokens))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


_GLTF_COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
                   5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_GLTF_ARITY = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def write_gltf(mesh: Mesh, path) -> Path:
    """Write a self-contained .gltf (embedded base64 buffer).

    Per-vertex attributes: positions always; normals/uvs when the
    mesh carries matching per-vertex data (face-indexed OBJ data is
    expanded so indices stay valid).
    """
    triangles = mesh.triangulated_faces()
    # Expand to per-corner vertices when uv/normal indexing differs
    # from position indexing, so nothing is silently dropped.
    expand = bool(mesh.face_uvs or mesh.face_normals)
    positions, normals, uvs, indices = [], [], [], []
    if expand:
        corner = 0
        # Rebuild triangles with their face_uv/normal corners.
        tri_faces = []
        for fi, face in enumerate(mesh.faces):
            for i in range(1, len(face) - 1):
                tri_faces.append((fi, (0, i, i + 1)))
        for fi, corners in tri_faces:
            for corner_idx in corners:
                vertex = mesh.faces[fi][corner_idx]
                positions.append(mesh.vertices[vertex])
                if fi < len(mesh.face_normals):
                    normals.append(
                        mesh.normals[mesh.face_normals[fi][corner_idx]])
                if fi < len(mesh.face_uvs):
                    uvs.append(mesh.uvs[mesh.face_uvs[fi][corner_idx]])
                indices.append(corner)
                corner += 1
    else:
        positions = list(mesh.vertices)
        if len(mesh.normals) == len(mesh.vertices):
            normals = list(mesh.normals)
        if len(mesh.uvs) == len(mesh.vertices):
            uvs = list(mesh.uvs)
        indices = [i for tri in triangles for i in tri]

    blob = bytearray()
    views, accessors = [], []

    def add_accessor(data: bytes, component: int, kind: str,
                     count: int, min_max=None) -> int:
        offset = len(blob)
        blob.extend(data)
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": offset,
                      "byteLength": len(data)})
        accessor = {"bufferView": len(views) - 1,
                    "componentType": component, "count": count,
                    "type": kind}
        if min_max:
            accessor["min"], accessor["max"] = min_max
        accessors.append(accessor)
        return len(accessors) - 1

    flat = [c for v in positions for c in v]
    lo, hi = mesh.bounds()
    pos_acc = add_accessor(struct.pack(f"<{len(flat)}f", *flat), 5126,
                           "VEC3", len(positions),
                           ([float(c) for c in lo], [float(c) for c in hi]))
    attributes = {"POSITION": pos_acc}
    if normals and len(normals) == len(positions):
        flat_n = [c for v in normals for c in v]
        attributes["NORMAL"] = add_accessor(
            struct.pack(f"<{len(flat_n)}f", *flat_n), 5126, "VEC3",
            len(normals))
    if uvs and len(uvs) == len(positions):
        flat_uv = [c for v in uvs for c in v]
        attributes["TEXCOORD_0"] = add_accessor(
            struct.pack(f"<{len(flat_uv)}f", *flat_uv), 5126, "VEC2",
            len(uvs))
    index_acc = add_accessor(
        struct.pack(f"<{len(indices)}I", *indices), 5125, "SCALAR",
        len(indices))
    document = {
        "asset": {"version": "2.0", "generator": "XSX Studio"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": mesh.name}],
        "meshes": [{"name": mesh.name, "primitives": [{
            "attributes": attributes, "indices": index_acc, "mode": 4}]}],
        "buffers": [{
            "byteLength": len(blob),
            "uri": "data:application/octet-stream;base64,"
                   + base64.b64encode(bytes(blob)).decode("ascii")}],
        "bufferViews": views,
        "accessors": accessors,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def read_gltf(path) -> Mesh:
    """Read the first mesh primitive of a .gltf (embedded or external
    buffer).  Sparse accessors and .glb containers are not supported
    and raise honestly."""
    path = Path(path)
    if path.suffix.lower() == ".glb":
        raise ValueError("binary .glb reading is not supported; "
                         "use .gltf JSON")
    document = json.loads(path.read_text(encoding="utf-8"))
    buffers = []
    for buffer in document.get("buffers", []):
        uri = buffer.get("uri", "")
        if uri.startswith("data:"):
            buffers.append(base64.b64decode(uri.split(",", 1)[1]))
        elif uri:
            buffers.append((path.parent / uri).read_bytes())
        else:
            raise ValueError("glTF buffer without uri is unsupported")

    def read_accessor(index: int) -> list:
        accessor = document["accessors"][index]
        if "sparse" in accessor:
            raise ValueError("sparse glTF accessors are not supported")
        view = document["bufferViews"][accessor["bufferView"]]
        fmt, size = _GLTF_COMPONENT[accessor["componentType"]]
        arity = _GLTF_ARITY[accessor["type"]]
        stride = view.get("byteStride", size * arity)
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        data = buffers[view.get("buffer", 0)]
        out = []
        for i in range(accessor["count"]):
            offset = start + i * stride
            values = struct.unpack_from(f"<{arity}{fmt}", data, offset)
            out.append(values[0] if arity == 1 else tuple(values))
        return out

    meshes = document.get("meshes") or []
    if not meshes or not meshes[0].get("primitives"):
        raise ValueError("glTF contains no mesh primitives")
    primitive = meshes[0]["primitives"][0]
    attributes = primitive.get("attributes", {})
    if "POSITION" not in attributes:
        raise ValueError("glTF primitive has no POSITION attribute")
    mesh = Mesh(name=meshes[0].get("name", path.stem))
    mesh.vertices = [tuple(v) for v in read_accessor(attributes["POSITION"])]
    if "NORMAL" in attributes:
        mesh.normals = [tuple(v) for v in read_accessor(attributes["NORMAL"])]
    if "TEXCOORD_0" in attributes:
        mesh.uvs = [tuple(v) for v in read_accessor(attributes["TEXCOORD_0"])]
    if "indices" in primitive:
        flat = read_accessor(primitive["indices"])
    else:
        flat = list(range(len(mesh.vertices)))
    mesh.faces = [tuple(flat[i:i + 3]) for i in range(0, len(flat) - 2, 3)]
    # glTF attributes are per-vertex; expose matching face indices.
    if mesh.uvs:
        mesh.face_uvs = list(mesh.faces)
    if mesh.normals:
        mesh.face_normals = list(mesh.faces)
    return mesh


# ----------------------------------------------------------------------
# Interchange: SVG
# ----------------------------------------------------------------------

_SVG_SHAPES = ("rect", "circle", "ellipse", "line", "polyline",
               "polygon", "path", "text", "image", "g")


@dataclass
class SvgDocument:
    """Parsed SVG: canvas size plus shape elements as dicts.

    Each element is ``{"tag": "rect", "attrs": {...}, "text": ...}``
    with attribute values kept as strings, so a read/write round-trip
    preserves geometry exactly.  Nested ``<g>`` children are kept in
    ``children``.
    """

    width: float = 0.0
    height: float = 0.0
    view_box: Optional[str] = None
    elements: list = field(default_factory=list)


def _svg_number(value, default=0.0) -> float:
    if value is None:
        return default
    text = str(value).strip()
    for unit in ("px", "pt", "mm", "cm", "in", "%"):
        if text.endswith(unit):
            text = text[:-len(unit)]
            break
    try:
        return float(text)
    except ValueError:
        return default


def _parse_svg_element(node) -> Optional[dict]:
    tag = node.tag.rsplit("}", 1)[-1]
    if tag not in _SVG_SHAPES:
        return None
    element = {"tag": tag, "attrs": dict(node.attrib)}
    if node.text and node.text.strip():
        element["text"] = node.text.strip()
    children = [c for c in (_parse_svg_element(child) for child in node)
                if c is not None]
    if children:
        element["children"] = children
    return element


def read_svg(path) -> SvgDocument:
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError(f"not an SVG document: {path}")
    doc = SvgDocument(
        width=_svg_number(root.get("width")),
        height=_svg_number(root.get("height")),
        view_box=root.get("viewBox"))
    if (doc.width == 0 or doc.height == 0) and doc.view_box:
        parts = doc.view_box.replace(",", " ").split()
        if len(parts) == 4:
            doc.width = doc.width or float(parts[2])
            doc.height = doc.height or float(parts[3])
    doc.elements = [e for e in (_parse_svg_element(child) for child in root)
                    if e is not None]
    return doc


_SVG_ATTR_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")


def _xml_safe_text(value: Any, field_name: str) -> str:
    """String form of an SVG text/attribute value, rejecting the
    control characters XML 1.0 cannot represent (they would produce
    a document no parser can read back)."""
    text = str(value)
    for char in text:
        code = ord(char)
        if code < 0x20 and char not in "\t\n\r":
            raise ValueError(
                f"SVG {field_name} contains control character "
                f"U+{code:04X}, which XML cannot represent")
        if code in (0xFFFE, 0xFFFF):
            raise ValueError(
                f"SVG {field_name} contains U+{code:04X}, "
                "which XML cannot represent")
    return text


def write_svg(doc: SvgDocument, path) -> Path:
    """Write ``doc`` as SVG with every attribute value and text node
    XML-escaped (``xml.sax.saxutils.quoteattr`` / ``escape``), so
    values containing ``& < > " '`` or markup like
    ``</text><script>...`` round-trip as inert data, never as
    injected elements.  Tag names are restricted to the shapes
    ``read_svg`` understands and attribute names must be valid XML
    names (no event-handler attributes); anything else raises
    ValueError instead of writing an unsafe document."""
    def render(element, indent="  "):
        if not isinstance(element, dict):
            raise ValueError(f"SVG element must be a dict, got {element!r}")
        tag = element.get("tag")
        if tag not in _SVG_SHAPES:
            raise ValueError(
                f"unsupported SVG element {tag!r}; "
                f"write_svg writes only {_SVG_SHAPES}")
        attrs = element.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise ValueError(f"SVG <{tag}> attrs must be a dict")
        rendered_attrs = []
        for key, value in attrs.items():
            name = str(key)
            if not _SVG_ATTR_NAME.match(name):
                raise ValueError(f"invalid SVG attribute name {name!r}")
            if name.lower().startswith("on"):
                raise ValueError(
                    f"SVG event-handler attribute {name!r} is not "
                    "written; it would execute when the file is opened")
            if name.lower().endswith("href") and str(value).strip() \
                    .lower().startswith(("javascript:", "vbscript:",
                                         "data:text/html")):
                raise ValueError(
                    f"SVG {name} value {value!r} is a script URL; "
                    "it is not written")
            rendered_attrs.append(
                f" {name}="
                f"{_xml_quoteattr(_xml_safe_text(value, f'attribute {name}'))}")
        attrs_text = "".join(rendered_attrs)
        children = element.get("children") or []
        text = _xml_safe_text(element.get("text", ""), "text")
        if not children and not text:
            return [f"{indent}<{tag}{attrs_text}/>"]
        lines = [f"{indent}<{tag}{attrs_text}>"]
        if text:
            lines.append(f"{indent}  {_xml_escape(text)}")
        for child in children:
            lines.extend(render(child, indent + "  "))
        lines.append(f"{indent}</{tag}>")
        return lines

    for label, value in (("width", doc.width), ("height", doc.height)):
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value < 0:
            raise ValueError(
                f"SVG {label} must be a finite number >= 0, got {value!r}")
    view_box = doc.view_box or f"0 0 {doc.width:g} {doc.height:g}"
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<svg xmlns="http://www.w3.org/2000/svg" '
             f'width="{doc.width:g}" height="{doc.height:g}" '
             f'viewBox={_xml_quoteattr(_xml_safe_text(view_box, "viewBox"))}>']
    for element in doc.elements:
        lines.extend(render(element))
    lines.append("</svg>")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ----------------------------------------------------------------------
# Interchange: WAV
# ----------------------------------------------------------------------

@dataclass
class WavData:
    """Uncompressed PCM WAV: exact frames plus format parameters."""

    sample_rate: int
    channels: int
    sample_width: int  # bytes per sample
    frames: bytes = b""

    @property
    def frame_count(self) -> int:
        denom = max(1, self.channels * self.sample_width)
        return len(self.frames) // denom

    @property
    def duration_seconds(self) -> float:
        return self.frame_count / self.sample_rate if self.sample_rate else 0.0

    def samples(self, channel: int = 0) -> list[int]:
        """Signed integer samples for one channel."""
        if not 0 <= channel < self.channels:
            raise IndexError(f"channel out of range: {channel}")
        fmt = {1: "B", 2: "h", 4: "i"}.get(self.sample_width)
        if fmt is None:
            raise ValueError(
                f"unsupported sample width {self.sample_width} bytes")
        total = self.frame_count * self.channels
        values = struct.unpack(f"<{total}{fmt}",
                               self.frames[:total * self.sample_width])
        if self.sample_width == 1:  # WAV 8-bit is unsigned
            values = tuple(v - 128 for v in values)
        return list(values[channel::self.channels])

    @classmethod
    def from_samples(cls, samples: Sequence[int], sample_rate: int = 44100,
                     channels: int = 1, sample_width: int = 2) -> "WavData":
        fmt = {1: "B", 2: "h", 4: "i"}[sample_width]
        if sample_width == 1:
            samples = [max(0, min(255, int(s) + 128)) for s in samples]
        frames = struct.pack(f"<{len(samples)}{fmt}",
                             *(int(s) for s in samples))
        return cls(sample_rate, channels, sample_width, frames)


def read_wav(path) -> WavData:
    with wave.open(str(path), "rb") as handle:
        if handle.getcomptype() != "NONE":
            raise ValueError("compressed WAV is not supported")
        return WavData(sample_rate=handle.getframerate(),
                       channels=handle.getnchannels(),
                       sample_width=handle.getsampwidth(),
                       frames=handle.readframes(handle.getnframes()))


def write_wav(wav: WavData, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(wav.channels)
        handle.setsampwidth(wav.sample_width)
        handle.setframerate(wav.sample_rate)
        handle.writeframes(wav.frames)
    return path


# ----------------------------------------------------------------------
# Generic conversion + capability detection (honest fallbacks)
# ----------------------------------------------------------------------

INTERCHANGE_ADAPTERS = {
    ".obj": {"read": read_obj, "write": write_obj, "kind": "mesh"},
    ".gltf": {"read": read_gltf, "write": write_gltf, "kind": "mesh"},
    ".svg": {"read": read_svg, "write": write_svg, "kind": "vector"},
    ".wav": {"read": read_wav, "write": write_wav, "kind": "audio"},
}


class CapabilityUnavailable(RuntimeError):
    """A format needs a library/tool that is not installed."""

    def __init__(self, name: str, fallback: str):
        super().__init__(
            f"{name} support is unavailable in this environment; "
            f"fallback: {fallback}")
        self.capability = name
        self.fallback = fallback


# capability -> (python modules, CLI tools, honest fallback)
_CAPABILITY_PROBES = {
    "USD": (("pxr",), ("usdcat", "usdchecker"),
            "export glTF (.gltf) via write_gltf instead"),
    "Alembic": (("alembic",), ("abcinfo", "abcecho"),
                "export an OBJ sequence or glTF instead"),
    "OTIO": (("opentimelineio",), ("otioconvert",),
             "export_timeline_json() writes a JSON timeline instead"),
    "OCIO": (("PyOpenColorIO",), ("ociocheck",),
             "treat pixels as sRGB and record the assumption"),
    "EXR": (("OpenEXR", "Imath"), ("exrheader",),
            "export 16-bit PNG via Pillow instead"),
}


# Formats XSX itself implements and tests, derived from the real
# adapter registry above plus the Pillow raster conversion in
# convert_asset().  ``tested`` means a test in tests/ exercises the
# read/write or conversion path; it is not claimed for anything else.
_IMPLEMENTED_FORMATS = {
    "OBJ": (".obj",), "glTF": (".gltf",), "SVG": (".svg",),
    "WAV": (".wav",), "PNG": (".png",), "JPEG": (".jpg", ".jpeg"),
    "WebP": (".webp",),
}


def detect_capabilities() -> dict:
    """Honest interchange capability report.

    Three distinct states, never conflated:

    * ``implemented`` -- XSX ships a working adapter (an entry in
      :data:`INTERCHANGE_ADAPTERS`, or the Pillow raster conversion
      in :func:`convert_asset`) and tests exercise it.
      ``available`` / ``import_supported`` / ``export_supported``
      are True only here.
    * ``detected_not_integrated`` -- a Python module or CLI tool for
      the format exists on this machine, but XSX has NO adapter
      wired to it.  Presence of ``pxr``/``usdcat`` etc. is reported
      in ``detected``/``via`` and is explicitly NOT support:
      ``available`` stays False.  (The previous report claimed
      import/export support from mere module/CLI presence; that
      false positive is what this state exists to prevent.)
    * ``unsupported`` -- not implemented and not even detected.

    Every entry carries ``status``, ``available``, ``detected``,
    ``tested``, ``via``, ``fallback``, ``extensions`` and
    ``import_supported`` / ``export_supported``.
    """
    report: dict[str, dict[str, Any]] = {}
    for name, extensions in _IMPLEMENTED_FORMATS.items():
        adapter = INTERCHANGE_ADAPTERS.get(extensions[0])
        if adapter is not None:
            via = (f"xsx.asset_library INTERCHANGE_ADAPTERS"
                   f"[{extensions[0]!r}] "
                   f"({adapter['read'].__name__}/{adapter['write'].__name__})")
            kind = adapter["kind"]
        else:  # raster images: Pillow conversion in convert_asset
            via = "Pillow raster conversion in convert_asset()"
            kind = "image"
        report[name] = {
            "status": "implemented",
            "available": True,
            "detected": True,
            "tested": True,
            "via": via,
            "fallback": None,
            "extensions": list(extensions),
            "kind": kind,
            "import_supported": True,
            "export_supported": True,
        }
    for name, (modules, tools, fallback) in _CAPABILITY_PROBES.items():
        found = None
        for module in modules:
            try:
                if importlib.util.find_spec(module) is not None:
                    found = f"python module {module}"
                    break
            except (ImportError, ValueError):
                continue
        if found is None:
            for tool in tools:
                if shutil.which(tool):
                    found = f"CLI tool {tool}"
                    break
        extensions = sorted(ext for ext, cap in _SUFFIX_CAPABILITY.items()
                            if cap == name)
        if found is not None:
            report[name] = {
                "status": "detected_not_integrated",
                "available": False,
                "detected": True,
                "tested": False,
                "via": found,
                "fallback": (f"{found} is present but XSX has no "
                             f"{name} adapter wired to it; {fallback}"),
                "extensions": extensions,
                "kind": None,
                "import_supported": False,
                "export_supported": False,
            }
        else:
            report[name] = {
                "status": "unsupported",
                "available": False,
                "detected": False,
                "tested": False,
                "via": None,
                "fallback": fallback,
                "extensions": extensions,
                "kind": None,
                "import_supported": False,
                "export_supported": False,
            }
    return report


capability_report = detect_capabilities


def require_capability(name: str) -> dict:
    """Return the capability entry if XSX actually implements it.

    Raises :class:`CapabilityUnavailable` for both ``unsupported``
    and ``detected_not_integrated`` formats -- a detected module or
    CLI tool is not an XSX adapter, so it must not satisfy a
    requirement."""
    report = detect_capabilities()
    key = next((k for k in report if k.lower() == str(name).lower()), None)
    if key is None:
        # Also accept an extension spelling (".obj", "obj", ".usd").
        ext = str(name).lower()
        if not ext.startswith("."):
            ext = "." + ext
        key = next((k for k, entry in report.items()
                    if ext in entry["extensions"]), None)
    if key is None:
        raise ValueError(f"unknown capability {name!r}; "
                         f"known: {sorted(report)}")
    entry = report[key]
    if entry["status"] != "implemented":
        raise CapabilityUnavailable(key, entry["fallback"])
    return entry


def export_timeline_json(clips: Sequence[dict], path,
                         fps: float = 24.0) -> Path:
    """OTIO fallback: write a plain JSON timeline.

    ``clips`` are dicts with at least ``name`` and ``duration``
    (frames); ``start`` defaults to the running cursor.
    """
    cursor = 0
    entries = []
    for clip in clips:
        duration = int(clip["duration"])
        start = int(clip.get("start", cursor))
        entries.append({"name": clip["name"], "start": start,
                        "duration": duration,
                        "source": clip.get("source")})
        cursor = max(cursor, start + duration)
    payload = {"format": "xsx-timeline-json", "fps": float(fps),
               "note": "OTIO fallback; install opentimelineio for .otio",
               "clips": entries}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


_SUFFIX_CAPABILITY = {".usd": "USD", ".usda": "USD", ".usdc": "USD",
                      ".abc": "Alembic", ".otio": "OTIO", ".exr": "EXR"}


def convert_asset(src, dst) -> Path:
    """Convert between supported interchange formats.

    Mesh OBJ <-> glTF, SVG -> SVG, WAV -> WAV, and raster images
    between PNG/JPEG/WebP via Pillow.  USD/Alembic/OTIO/EXR targets
    or sources raise :class:`CapabilityUnavailable` with the honest
    fallback when the supporting library is absent.
    """
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise FileNotFoundError(f"source not found: {src}")
    for suffix in (src.suffix.lower(), dst.suffix.lower()):
        capability = _SUFFIX_CAPABILITY.get(suffix)
        if capability:
            # USD/Alembic/OTIO/EXR have no XSX adapter; this raises
            # CapabilityUnavailable whether or not a module/CLI for
            # the format happens to be installed (detected is not
            # integrated), with the honest fallback in the message.
            require_capability(capability)
    src_ext, dst_ext = src.suffix.lower(), dst.suffix.lower()
    if src_ext in (".obj", ".gltf") and dst_ext in (".obj", ".gltf"):
        mesh = INTERCHANGE_ADAPTERS[src_ext]["read"](src)
        return INTERCHANGE_ADAPTERS[dst_ext]["write"](mesh, dst)
    if src_ext == ".svg" and dst_ext == ".svg":
        return write_svg(read_svg(src), dst)
    if src_ext == ".wav" and dst_ext == ".wav":
        return write_wav(read_wav(src), dst)
    image_exts = {".png", ".jpg", ".jpeg", ".webp"}
    if src_ext in image_exts and dst_ext in image_exts:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as img:
            converted = img.convert(
                "RGB" if dst_ext in (".jpg", ".jpeg") else "RGBA")
            converted.save(dst)
        return dst
    raise ValueError(f"unsupported conversion: {src_ext} -> {dst_ext}")
