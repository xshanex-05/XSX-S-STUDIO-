"""Externalize large binary blobs out of a project manifest dict.

Drawing layers live in ``Asset.metadata["cel_editor"]`` as base64 PNG
strings, so a busy 2D project inflates ``project.xsx.json`` past the
sync server's 16 MiB JSON body limit even though the sync asset
endpoint streams binaries of any size.  This module is the bridge:

* :func:`externalize_manifest` walks a manifest (or bare project)
  dict, writes every cel-editor layer image, every ``*_b64`` string
  and every other large strict-base64 string to a content-addressed
  file ``<asset_root>/assets/<sha256>.bin`` and replaces the string
  with a small ref dict::

      {"asset_ref": "assets/<sha256>.bin", "sha256": "<hex>",
       "size": <decoded bytes>, "kind": "cel_layer_image",
       "encoding": "base64"}

  (data-URI values keep their ``data:...;base64,`` prefix in an extra
  ``prefix`` field so rehydration is exact).  Identical blobs dedupe
  to one file.  Writes are temp-file + fsync + ``os.replace``, and a
  file already present with a matching hash is left untouched, so
  re-running is a safe no-op (idempotent: already-externalized refs
  pass through, after verifying the file is really there).

* :func:`rehydrate_manifest` is the exact inverse: each ref is read
  back, size- and sha256-verified, and turned into the original
  base64 string.  Missing, corrupt or escaping refs raise clear
  errors naming the ref; nothing is silently substituted.

* If the input is a manifest envelope (``{"format": ..., "project":
  {...}, "content_hash": ...}``) the ``content_hash`` is recomputed
  over the transformed project, matching ``xsx/project.py`` and the
  sync server's canonical JSON, so an externalized manifest can be
  pushed as-is and a rehydrated one hashes back to the original.

Pure dict + directory functions: no ``Project`` import, no import
cycle, stdlib only.  ``asset_root`` is the project directory; refs
are relative to it, which is also the path used on the sync server
(``PUT /v1/projects/{id}/assets/assets/<sha256>.bin``).
"""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

DEFAULT_THRESHOLD_BYTES = 64 * 1024
ASSET_SUBDIR = "assets"
_REF_RE = re.compile(r"^assets/[0-9a-f]{64}\.bin$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
_DATA_URI_RE = re.compile(r"^(data:[^,]*;base64,)(.*)$", re.DOTALL)
_CHUNK = 1024 * 1024


class ProjectAssetError(Exception):
    """Base class for external-asset failures."""


class MissingAssetError(ProjectAssetError):
    """A ref points at a file that is not under the asset root."""


class CorruptAssetError(ProjectAssetError):
    """An asset file's size or sha256 does not match its ref."""


class InvalidRefError(ProjectAssetError):
    """A ref dict is malformed or escapes the asset root."""


@dataclass
class ExternalizeResult:
    manifest: dict
    refs: list[dict] = field(default_factory=list)
    report: dict = field(default_factory=dict)


# --------------------------------------------------------------- helpers
def canonical_json(data: Any) -> str:
    """Same canonical form as xsx/project.py and the sync server."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def content_hash(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def manifest_bytes(manifest: Any) -> int:
    """Size of the manifest as canonical JSON (what sync sends)."""
    return len(canonical_json(manifest).encode("utf-8"))


def manifest_size_report(before: Any, after: Any,
                         refs: Optional[list[dict]] = None) -> dict:
    before_bytes = manifest_bytes(before)
    after_bytes = manifest_bytes(after)
    refs = refs if refs is not None else collect_refs(after)
    return {
        "manifest_bytes_before": before_bytes,
        "manifest_bytes_after": after_bytes,
        "manifest_bytes_saved": before_bytes - after_bytes,
        "external_asset_count": len(refs),
        "external_asset_bytes": sum(int(r["size"]) for r in refs),
    }


def is_asset_ref(value: Any) -> bool:
    """True for a ref dict produced by :func:`externalize_manifest`."""
    return isinstance(value, dict) \
        and isinstance(value.get("asset_ref"), str) \
        and isinstance(value.get("sha256"), str) \
        and bool(_SHA_RE.match(value["sha256"])) \
        and isinstance(value.get("size"), int) \
        and not isinstance(value.get("size"), bool) \
        and value["size"] >= 0 \
        and isinstance(value.get("kind"), str) \
        and value.get("encoding") in ("base64", "bytes")


def collect_refs(data: Any) -> list[dict]:
    """Every distinct external-asset ref in ``data``, sorted by path.

    Duplicate occurrences of the same blob collapse to one ref (they
    share one content-addressed file).  Malformed ref-shaped dicts
    raise :class:`InvalidRefError` instead of being skipped, so a
    hand-edited ref cannot slip past verification."""
    found: dict[str, dict] = {}

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if "asset_ref" in node:
                if not is_asset_ref(node):
                    raise InvalidRefError(
                        f"malformed external asset ref at {path}: "
                        f"{node!r}")
                _validate_ref(node, path)
                found[node["asset_ref"]] = dict(node)
                return
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else str(key))
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")

    walk(data, "")
    return [found[key] for key in sorted(found)]


def _validate_ref(ref: dict, path: str = "") -> None:
    where = f" at {path}" if path else ""
    asset_ref = ref["asset_ref"]
    if not _REF_RE.match(asset_ref):
        raise InvalidRefError(
            f"external asset ref{where} must look like "
            f"'assets/<sha256>.bin', got {asset_ref!r}")
    if asset_ref != f"{ASSET_SUBDIR}/{ref['sha256']}.bin":
        raise InvalidRefError(
            f"external asset ref{where} path {asset_ref!r} does not "
            f"match its sha256 {ref['sha256']!r}")
    prefix = ref.get("prefix")
    if prefix is not None and not (
            isinstance(prefix, str) and _DATA_URI_RE.match(prefix + "x")):
        raise InvalidRefError(
            f"external asset ref{where} has a bad data-URI prefix "
            f"{prefix!r}")


def _ref_path(asset_root: Path, ref: dict) -> Path:
    _validate_ref(ref)
    root = Path(asset_root).resolve()
    target = (root / ref["asset_ref"]).resolve()
    if not target.is_relative_to(root):
        raise InvalidRefError(
            f"external asset ref {ref['asset_ref']!r} escapes the "
            f"asset root {root}")
    return target


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex[:12])
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass  # directory fsync is best-effort on some platforms


def write_asset_bytes(asset_root: Path | str, data: bytes,
                      kind: str = "base64_blob",
                      encoding: str = "base64",
                      prefix: Optional[str] = None) -> dict:
    """Store ``data`` content-addressed under ``asset_root``; return
    its ref.  An existing file with a matching hash is kept as-is
    (safe retry); a corrupt file at that path is replaced atomically."""
    digest = hashlib.sha256(data).hexdigest()
    ref: dict[str, Any] = {
        "asset_ref": f"{ASSET_SUBDIR}/{digest}.bin",
        "sha256": digest,
        "size": len(data),
        "kind": kind,
        "encoding": encoding,
    }
    if prefix:
        ref["prefix"] = prefix
    target = _ref_path(Path(asset_root), ref)
    if target.is_file():
        existing_sha, existing_size = _sha256_file(target)
        if existing_sha == digest and existing_size == len(data):
            return ref
    _atomic_write(target, data)
    return ref


def read_asset(asset_root: Path | str, ref: dict) -> bytes:
    """Verified bytes for ``ref``; clear errors when missing/corrupt."""
    if not is_asset_ref(ref):
        raise InvalidRefError(f"malformed external asset ref: {ref!r}")
    target = _ref_path(Path(asset_root), ref)
    if not target.is_file():
        raise MissingAssetError(
            f"external asset missing: {ref['asset_ref']} "
            f"(sha256 {ref['sha256']}, {ref['size']} bytes) not found "
            f"under {asset_root}; download/sync it before opening "
            f"the project")
    data = target.read_bytes()
    if len(data) != ref["size"]:
        raise CorruptAssetError(
            f"external asset corrupt: {ref['asset_ref']} is "
            f"{len(data)} bytes, ref says {ref['size']}")
    digest = hashlib.sha256(data).hexdigest()
    if digest != ref["sha256"]:
        raise CorruptAssetError(
            f"external asset corrupt: {ref['asset_ref']} sha256 "
            f"{digest}, ref says {ref['sha256']}")
    return data


def verify_refs(data: Any, asset_root: Path | str) -> dict:
    """Hash-verify every ref in ``data`` against files on disk.

    Raises on the first missing/corrupt asset (use
    :func:`collect_refs` + :func:`read_asset` to inspect them one by
    one); returns a small report when everything checks out."""
    refs = collect_refs(data)
    total = 0
    for ref in refs:
        target = _ref_path(Path(asset_root), ref)
        if not target.is_file():
            raise MissingAssetError(
                f"external asset missing: {ref['asset_ref']} "
                f"(sha256 {ref['sha256']}, {ref['size']} bytes) not "
                f"found under {asset_root}")
        digest, size = _sha256_file(target)
        if size != ref["size"] or digest != ref["sha256"]:
            raise CorruptAssetError(
                f"external asset corrupt: {ref['asset_ref']} is "
                f"{size} bytes sha256 {digest}, ref says "
                f"{ref['size']} bytes sha256 {ref['sha256']}")
        total += size
    return {"external_asset_count": len(refs),
            "external_asset_bytes": total, "verified": True}


# ------------------------------------------------------------ externalize
def _decode_b64(text: str) -> Optional[bytes]:
    """Strict canonical base64 -> bytes, else None.

    The re-encode check rejects long ordinary strings that merely use
    the base64 alphabet (ids, hex, prose without spaces): only text
    that round-trips exactly is treated as an embedded blob."""
    if not text or len(text) % 4 or not _B64_RE.match(text):
        return None
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    if base64.b64encode(data).decode("ascii") != text:
        return None
    return data


def externalize_manifest(manifest: dict, asset_root: Path | str,
                         threshold_bytes: int =
                         DEFAULT_THRESHOLD_BYTES,
                         check_existing_refs: bool = True
                         ) -> ExternalizeResult:
    """Return ``manifest`` with large binary blobs moved to files.

    Cel-editor layer images and ``*_b64`` values are always
    externalized (they are binary by definition); any other string
    is externalized when it is strict canonical base64 (optionally a
    ``data:...;base64,`` URI) decoding to more than
    ``threshold_bytes``.  ``bytes`` values over the threshold are
    externalized too and rehydrate back to ``bytes``.  The input is
    not mutated.  A cel layer image that is a non-empty string but
    not valid base64 raises :class:`ProjectAssetError` naming its
    path instead of silently staying embedded."""
    if not isinstance(manifest, dict):
        raise ProjectAssetError("manifest must be a dict")
    if threshold_bytes < 0:
        raise ProjectAssetError("threshold_bytes must be >= 0")
    root = Path(asset_root)
    occurrences = 0
    written: dict[str, dict] = {}  # sha256 -> ref, this run
    verified: set[str] = set()  # existing refs already hash-checked

    def store(data: bytes, kind: str, encoding: str,
              prefix: Optional[str] = None) -> dict:
        nonlocal occurrences
        occurrences += 1
        digest = hashlib.sha256(data).hexdigest()
        cached = written.get(digest)
        if cached is not None and cached["encoding"] == encoding \
                and cached.get("prefix") == prefix:
            return dict(cached)
        ref = write_asset_bytes(root, data, kind=kind,
                                encoding=encoding, prefix=prefix)
        written[digest] = ref
        return dict(ref)

    def walk(node: Any, path: str, key: Optional[str]) -> Any:
        if isinstance(node, dict):
            if "asset_ref" in node:
                if not is_asset_ref(node):
                    raise InvalidRefError(
                        f"malformed external asset ref at {path}: "
                        f"{node!r}")
                _validate_ref(node, path)
                if check_existing_refs \
                        and node["sha256"] not in verified:
                    verify_refs(node, root)
                    verified.add(node["sha256"])
                return copy.deepcopy(node)
            return {k: walk(v, f"{path}.{k}" if path else str(k), k)
                    for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, f"{path}[{i}]", key)
                    for i, v in enumerate(node)]
        if isinstance(node, tuple):
            return tuple(walk(v, f"{path}[{i}]", key)
                         for i, v in enumerate(node))
        if isinstance(node, (bytes, bytearray)):
            data = bytes(node)
            if len(data) > threshold_bytes:
                return store(data, "binary_bytes", "bytes")
            return node
        if isinstance(node, str) and node:
            always = key == "image" and ".cel_editor." in f".{path}." \
                or (key is not None and (key == "embedded_b64"
                                         or key.endswith("_b64")))
            prefix = None
            text = node
            uri = _DATA_URI_RE.match(node)
            if uri:
                prefix, text = uri.group(1), uri.group(2)
            data = _decode_b64(text)
            if data is None:
                if always and prefix is None and key == "image":
                    raise ProjectAssetError(
                        f"cel_editor layer image at {path} is not "
                        f"valid base64; refusing to externalize a "
                        f"corrupt layer silently")
                return node
            if always or len(data) > threshold_bytes:
                kind = "cel_layer_image" if key == "image" \
                    and ".cel_editor." in f".{path}." else \
                    "embedded_b64" if always else "base64_blob"
                return store(data, kind, "base64", prefix)
            return node
        return node

    result = walk(manifest, "", None)
    result = _refresh_envelope_hash(result)
    refs = collect_refs(result)
    try:
        report = manifest_size_report(manifest, result, refs)
    except (TypeError, ValueError):
        # A dict still holding raw bytes / non-JSON values has no
        # canonical JSON size; report that honestly instead of
        # failing an otherwise successful externalize.
        report = {"manifest_bytes_before": None,
                  "manifest_bytes_after": None,
                  "manifest_bytes_saved": None,
                  "external_asset_count": len(refs),
                  "external_asset_bytes":
                      sum(int(r["size"]) for r in refs)}
    report.update({
        "threshold_bytes": threshold_bytes,
        "externalized_occurrences": occurrences,
        "asset_root": str(root),
    })
    return ExternalizeResult(manifest=result, refs=refs, report=report)


# ------------------------------------------------------------- rehydrate
def rehydrate_manifest(manifest: dict,
                       asset_root: Path | str) -> dict:
    """Inverse of :func:`externalize_manifest`: refs become the
    original base64 strings (or ``bytes``), hash-verified.  The
    input is not mutated; a missing/corrupt asset raises and no
    partial manifest is returned."""
    if not isinstance(manifest, dict):
        raise ProjectAssetError("manifest must be a dict")
    root = Path(asset_root)
    cache: dict[str, bytes] = {}

    def walk(node: Any, path: str) -> Any:
        if isinstance(node, dict):
            if "asset_ref" in node:
                if not is_asset_ref(node):
                    raise InvalidRefError(
                        f"malformed external asset ref at {path}: "
                        f"{node!r}")
                try:
                    data = cache.get(node["sha256"])
                    if data is None:
                        data = read_asset(root, node)
                        cache[node["sha256"]] = data
                except ProjectAssetError as exc:
                    raise type(exc)(f"{exc} (referenced at {path})") \
                        from exc
                if len(data) != node["size"]:
                    raise CorruptAssetError(
                        f"external asset corrupt: "
                        f"{node['asset_ref']} is {len(data)} bytes, "
                        f"ref at {path} says {node['size']}")
                if node["encoding"] == "bytes":
                    return data
                return (node.get("prefix") or "") + \
                    base64.b64encode(data).decode("ascii")
            return {k: walk(v, f"{path}.{k}" if path else str(k))
                    for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, f"{path}[{i}]")
                    for i, v in enumerate(node)]
        if isinstance(node, tuple):
            return tuple(walk(v, f"{path}[{i}]")
                         for i, v in enumerate(node))
        return node

    return _refresh_envelope_hash(walk(manifest, ""))


def _refresh_envelope_hash(manifest: dict) -> dict:
    """Recompute ``content_hash`` when ``manifest`` is an envelope,
    so the transformed manifest stays self-consistent for the sync
    server / project loader hash check."""
    if isinstance(manifest.get("project"), dict) \
            and "content_hash" in manifest:
        try:
            digest = content_hash(manifest["project"])
        except (TypeError, ValueError):
            # Non-JSON values (raw bytes) have no canonical hash;
            # leave the recorded one untouched rather than fail.
            return manifest
        manifest = dict(manifest)
        manifest["content_hash"] = digest
    return manifest


__all__ = [
    "ASSET_SUBDIR", "DEFAULT_THRESHOLD_BYTES", "CorruptAssetError",
    "ExternalizeResult", "InvalidRefError", "MissingAssetError",
    "ProjectAssetError", "canonical_json", "collect_refs",
    "content_hash", "externalize_manifest", "is_asset_ref",
    "manifest_bytes", "manifest_size_report", "read_asset",
    "rehydrate_manifest", "verify_refs", "write_asset_bytes",
]
