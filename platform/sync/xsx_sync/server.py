"""XSX Studio sync server: authenticated workstation bridge.

Stdlib only (http.server + ssl + hashlib).  The shared project model
is the canonical XSX manifest (``xsx/project.py``): a JSON object
``{"format": "xsx-project", "version": 2, "content_hash": ...,
"project": {...}}`` where ``content_hash`` is sha256 of the canonical
JSON (sorted keys, tight separators) of the project object.  This
module deliberately does not import ``xsx`` so the server runs on a
bare Python install; it validates/migrates the manifest envelope and
recomputes the hash exactly as the core does.

Auth model
----------
* The operator starts the server; it prints a one-time pairing code
  (or one is supplied with ``--pairing-code``).  Only a salted PBKDF2
  hash of the code is stored, it expires, it is single-use, and failed
  attempts are counted and lock pairing after ``MAX_PAIR_FAILURES``.
* ``POST /v1/pair`` exchanges the code for a high-entropy bearer
  token.  Only ``sha256(token)`` is stored.  Tokens can be revoked.
* EVERY other endpoint -- health, project list/open/create, sync
  push/pull, patch, assets, render trigger/monitor/cancel, exports --
  returns 401 without a valid ``Authorization: Bearer <token>``.
  There is no unauthenticated render or project access, ever.
* TLS: pass ``--tls-cert``/``--tls-key`` for HTTPS.  Binding a
  non-loopback address without TLS is refused unless the operator
  passes ``--allow-insecure-lan`` (labelled dangerous in health and
  logs).  Plain HTTP on loopback is labelled ``localhost-dev-http``.

Sync model
----------
Each project carries a monotonic ``revision`` and a version vector
``{client_id: writes}``.  Push/patch must name the ``base_revision``
they edited; a stale base is a 409 conflict: the server manifest is
untouched, the client's manifest is preserved under ``conflicts/``,
and both revisions are returned.  Nothing is silently overwritten.

Large binary blobs (cel-editor layers) are externalized out of the
manifest into content-addressed files ``assets/<sha256>.bin`` (see
``xsx/project_assets.py``) and referenced from the manifest by
``{"asset_ref", "sha256", "size", "kind", "encoding"}`` dicts, so the
JSON manifest stays far under the 16 MiB body cap while the blobs
stream through the asset endpoint.  Upload the asset files first
(re-uploading a present, hash-verified file is a safe no-op the
client skips via ``GET .../asset-files`` or ``HEAD .../assets/...``),
then push the manifest: a push/create whose refs are missing or
corrupt on the server is rejected 422 and nothing is stored, so the
stored manifest never dangles.  Asset uploads stream to a temp file,
are sha256-verified, then atomically moved into place, so an
interrupted upload never corrupts the previous file.

Durability: every write is temp-file + fsync + ``os.replace`` +
directory fsync, preceded by a journal intent record.  On startup,
leftover temp files are removed and interrupted render jobs are
marked ``interrupted`` (never silently resumed or lost).  Request
bodies stream in bounded chunks under a hard cap enforced during
the read (assets to a temp file, hashed as they arrive); downloads
stream the same way, so no body or file is ever loaded whole.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import ssl
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, unquote, urlparse

MANIFEST_FORMAT = "xsx-project"
MANIFEST_VERSION = 2  # schema v2 canonical V1 systems (2027-01-02)
MANIFEST_NAME = "project.xsx.json"
SERVER_VERSION = "0.1.0"
MAX_PAIR_FAILURES = 5
PAIRING_TTL_SECONDS = 600
TOKEN_TTL_SECONDS = 90 * 24 * 3600
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_ASSET_BYTES = 2 * 1024 * 1024 * 1024
MAX_RENDER_FRAMES = 100_000
MAX_FRAME_NUMBER = 1_000_000
# Unconsumed request bodies up to this size are drained so the
# keep-alive connection stays in sync; larger ones close it instead.
MAX_DRAIN_BYTES = MAX_JSON_BYTES
# Request bodies are never loaded whole: they stream in bounded
# chunks (assets to a temp file under the store root), the hard cap
# is enforced while reading, and a body that stalls mid-read times
# out instead of holding a handler thread forever.
BODY_CHUNK_BYTES = 64 * 1024
BODY_READ_TIMEOUT_SECONDS = 60.0
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RESERVED = {MANIFEST_NAME, "sync.json", "journal.log", "conflicts",
             "exports", "renders"}
_SHOT_PATCH_FIELDS = {"start", "end", "subject", "purpose", "scale",
                      "camera_id", "scene_id", "lens_mm", "lens_end_mm",
                      "eyeline_deg", "screen_side", "easing"}
_STATUSES = {"draft", "in_progress", "review", "approved", "final",
             "blocked", "archived"}


class SyncError(Exception):
    def __init__(self, status: int, message: str,
                 payload: Optional[dict] = None):
        super().__init__(message)
        self.status = status
        self.payload = payload or {}


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def content_hash(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def _now() -> float:
    return time.time()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex[:12])
    with open(tmp, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass  # directory fsync is best-effort on some platforms


def _atomic_json(path: Path, obj: Any) -> None:
    _atomic_write(path, (json.dumps(obj, sort_keys=True, indent=2,
                                    ensure_ascii=False) + "\n").encode())


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _sha256_file(path: Path) -> tuple[str, int]:
    """(sha256, size) of a file, hashed in bounded chunks."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(BODY_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _atomic_move(src: Path, path: Path) -> None:
    """fsync + os.replace a streamed temp file into place (same
    filesystem: upload temps live under the store root), then fsync
    the destination directory like _atomic_write does."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(src, "rb") as handle:
            os.fsync(handle.fileno())
    except OSError:
        pass  # the upload path already fsynced before closing
    os.replace(src, path)
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def stream_request_body(rfile, length: int, limit: int,
                        sink: Callable[[bytes], None]) -> int:
    """Stream exactly ``length`` body bytes to ``sink`` in bounded
    chunks, enforcing ``limit`` during the read.

    A declared length over the limit is rejected before a single
    byte is read.  Each read asks for at most one chunk and never
    past limit+1 total, and a chunk that would cross the limit is
    rejected before it reaches the sink, so memory/disk use stays
    bounded by the cap even if the peer sends more than declared.
    Returns the byte count; raises SyncError 413/400."""
    if length > limit:
        raise SyncError(413, f"body exceeds {limit} bytes")
    total = 0
    remaining = length
    while remaining > 0:
        want = min(BODY_CHUNK_BYTES, remaining, limit + 1 - total)
        chunk = rfile.read(want)
        if not chunk:
            raise SyncError(400, "request body truncated")
        if total + len(chunk) > limit:
            raise SyncError(413, f"body exceeds {limit} bytes")
        sink(chunk)
        total += len(chunk)
        remaining -= len(chunk)
    return total


# ------------------------------------------------------------ manifest
_DICT_SECTIONS = ("metadata", "timeline", "director", "art_direction",
                  "environment", "graph", "lighting", "audio",
                  "physics", "render_spec", "export_spec")
_LIST_SECTIONS = ("assets", "scenes", "characters", "motions",
                  "behaviours", "cameras", "materials", "vfx",
                  "deformers")
_STR_FIELDS = ("idea", "dimension", "backend")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value)


def _validate_project_sections(project: dict) -> None:
    """Reject wrong-typed manifest sections with 422.

    Without this, e.g. ``metadata: "x"`` was stored happily and then
    crashed every later list/health call (``"x".get(...)``) -- one
    bad push permanently poisoned the project list."""
    name = project.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SyncError(422, "manifest project needs a name string")
    for field in _STR_FIELDS:
        if field in project and not isinstance(project[field], str):
            raise SyncError(422, f"project.{field} must be a string")
    for field in ("fps", "duration"):
        if field in project and (not _is_number(project[field])
                                 or project[field] <= 0):
            raise SyncError(
                422, f"project.{field} must be a finite number > 0")
    for key in _DICT_SECTIONS:
        if key in project and not isinstance(project[key], dict):
            raise SyncError(422, f"project.{key} must be an object")
    if "canvas" in project and project["canvas"] is not None \
            and not isinstance(project["canvas"], dict):
        raise SyncError(422, "project.canvas must be an object or null")
    for key in _LIST_SECTIONS:
        if key not in project:
            continue
        if not isinstance(project[key], list) or not all(
                isinstance(item, dict) for item in project[key]):
            raise SyncError(
                422, f"project.{key} must be a list of objects")
    if "project_types" in project:
        types = project["project_types"]
        if not isinstance(types, list) or not all(
                isinstance(t, str) for t in types):
            raise SyncError(
                422, "project.project_types must be a list of strings")
    timeline = project.get("timeline")
    if isinstance(timeline, dict):
        if "layers" in timeline and (
                not isinstance(timeline["layers"], list) or not all(
                    isinstance(x, dict) for x in timeline["layers"])):
            raise SyncError(
                422, "project.timeline.layers must be a list of objects")
        for field in ("fps", "duration"):
            if field in timeline and (not _is_number(timeline[field])
                                      or timeline[field] <= 0):
                raise SyncError(
                    422, f"project.timeline.{field} must be a finite "
                         "number > 0")
    director = project.get("director")
    if isinstance(director, dict):
        if "shots" in director and (
                not isinstance(director["shots"], list) or not all(
                    isinstance(x, dict) for x in director["shots"])):
            raise SyncError(
                422, "project.director.shots must be a list of objects")
        if "options" in director \
                and not isinstance(director["options"], dict):
            raise SyncError(
                422, "project.director.options must be an object")
    metadata = project.get("metadata")
    if isinstance(metadata, dict) and "shot_status" in metadata \
            and not isinstance(metadata["shot_status"], dict):
        raise SyncError(
            422, "project.metadata.shot_status must be an object")


def migrate_manifest(manifest: Any) -> dict:
    """Validate + migrate a manifest envelope to MANIFEST_VERSION.

    v0 (pre-versioning: missing ``version`` and/or missing project
    sections) is upgraded by filling the core defaults.  A newer
    version is rejected loudly, never guessed at.  The content hash
    is verified for current-version manifests and recomputed after
    migration."""
    if not isinstance(manifest, dict):
        raise SyncError(422, "manifest must be a JSON object")
    if manifest.get("format", MANIFEST_FORMAT) != MANIFEST_FORMAT:
        raise SyncError(422, f"format must be {MANIFEST_FORMAT!r}")
    version = manifest.get("version", 0)
    if isinstance(version, bool) or not isinstance(version, int):
        raise SyncError(422, "manifest version must be an integer")
    if version > MANIFEST_VERSION:
        raise SyncError(
            422, f"unsupported manifest version {version}; this server "
                 f"reads up to {MANIFEST_VERSION} -- upgrade the server")
    project = manifest.get("project", manifest if version == 0 else None)
    if not isinstance(project, dict):
        raise SyncError(422, "manifest project must be an object with a name")
    try:
        project = json.loads(json.dumps(project))  # deep copy, JSON-only
    except (TypeError, ValueError):
        raise SyncError(422, "manifest project must be JSON data")
    _validate_project_sections(project)
    if version < MANIFEST_VERSION:
        fps = project.setdefault("fps", 24.0)
        duration = project.setdefault("duration", 4.0)
        project.setdefault("idea", "")
        project.setdefault("dimension", "3d")
        project.setdefault("project_types", [])
        for key in ("assets", "scenes", "characters", "motions",
                    "behaviours", "cameras", "materials", "vfx",
                    "deformers"):
            project.setdefault(key, [])
        project.setdefault("timeline", {"duration": duration, "fps": fps,
                                        "layers": [],
                                        "stop_motion_pose_fps": None})
        project.setdefault("director", {"shots": [], "duration": duration,
                                        "options": {}})
        project.setdefault("metadata", {})
        project.setdefault("backend", "blender")
    _validate_project_sections(project)
    try:
        digest = content_hash(project)
    except (TypeError, ValueError):
        # e.g. a NaN/Infinity nested in metadata: canonical JSON
        # refuses it, so it is a bad manifest, not a server error.
        raise SyncError(
            422, "manifest contains non-finite or non-JSON values")
    if version >= 1:
        recorded = manifest.get("content_hash")
        if recorded is not None and recorded != digest:
            raise SyncError(
                422, "manifest content_hash mismatch; the manifest was "
                     "edited or corrupted outside the studio")
    return {"format": MANIFEST_FORMAT, "version": MANIFEST_VERSION,
            "content_hash": digest, "project": project}


def minimal_manifest(name: str, dimension: str = "3d",
                     fps: float = 24.0, duration: float = 4.0) -> dict:
    return migrate_manifest({"format": MANIFEST_FORMAT, "version": 0,
                             "project": {"name": name,
                                         "dimension": dimension,
                                         "fps": fps,
                                         "duration": duration}})


def blender_render_command(blender_exe: str, blend_path: str,
                           job: dict) -> list[str]:
    """Argv that runs the add-on render queue headlessly in Blender.

    The add-on operator is ``bpy.ops.xsx.run_render_queue()``
    (studio_addon/xsx_studio/render_queue.py).  Frame range is passed
    through scene properties the operator already honours via its
    queued jobs; the job record here is the sync-side queue entry."""
    expr = ("import bpy, sys; "
            "bpy.ops.xsx.run_render_queue()")
    return [blender_exe, "-b", blend_path, "--factory-startup",
            "--python-expr", expr]


# --------------------------------------------------------------- store
class SyncStore:
    """On-disk state: auth hashes, projects, conflicts, render jobs."""

    def __init__(self, root: Path | str,
                 render_executor: Optional[Callable] = None,
                 blender_exe: Optional[str] = None):
        self.root = Path(root)
        self.projects_dir = self.root / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.auth_path = self.root / "auth.json"
        self.lock = threading.RLock()
        self.render_executor = render_executor
        self.blender_exe = blender_exe
        self._cancel_events: dict[str, threading.Event] = {}
        self._processes: dict[str, subprocess.Popen] = {}
        self._recover()

    # -- durability -------------------------------------------------
    def _recover(self) -> None:
        """Interrupted-write safety: drop temp files, mark render jobs
        that were running at shutdown as interrupted (preserved, not
        silently resumed), journal the recovery."""
        removed = 0
        for tmp in self.root.rglob("*.tmp-*"):
            if tmp.is_file():
                tmp.unlink()
                removed += 1
        for jobs_path in self.projects_dir.glob("*/renders/jobs.json"):
            jobs = _read_json(jobs_path, [])
            changed = False
            for job in jobs if isinstance(jobs, list) else []:
                if job.get("status") in ("running", "cancelling"):
                    job["status"] = "interrupted"
                    job["finished_at"] = _now()
                    changed = True
            if changed:
                _atomic_json(jobs_path, jobs)
        if removed:
            self._journal_root({"event": "recovery",
                                "removed_temp_files": removed})

    def _journal_root(self, entry: dict) -> None:
        entry = {"at": _now(), **entry}
        with open(self.root / "journal.log", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def _journal(self, project_dir: Path, entry: dict) -> None:
        entry = {"at": _now(), **entry}
        with open(project_dir / "journal.log", "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    # -- auth --------------------------------------------------------
    def _auth(self) -> dict:
        data = _read_json(self.auth_path, {})
        return data if isinstance(data, dict) else {}

    def _save_auth(self, data: dict) -> None:
        _atomic_json(self.auth_path, data)
        try:
            os.chmod(self.auth_path, 0o600)
        except OSError:
            pass

    def set_pairing_code(self, code: str,
                         ttl: float = PAIRING_TTL_SECONDS) -> None:
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", code.encode(), salt,
                                     120_000)
        with self.lock:
            data = self._auth()
            data["pairing"] = {"salt": salt.hex(), "hash": digest.hex(),
                               "expires_at": _now() + ttl, "failures": 0}
            self._save_auth(data)

    def pair(self, code: str, client_id: str,
             device_name: str = "") -> dict:
        if not isinstance(code, str) or not code:
            raise SyncError(401, "pairing code required")
        client_id = self._check_id(client_id, "client_id")
        with self.lock:
            data = self._auth()
            pairing = data.get("pairing")
            if not pairing or pairing.get("expires_at", 0) < _now():
                raise SyncError(401, "no active pairing code; ask the "
                                     "workstation operator to restart "
                                     "pairing")
            if pairing.get("failures", 0) >= MAX_PAIR_FAILURES:
                raise SyncError(429, "pairing locked after too many "
                                     "failed attempts; restart pairing "
                                     "on the workstation")
            digest = hashlib.pbkdf2_hmac(
                "sha256", code.encode(),
                bytes.fromhex(pairing["salt"]), 120_000)
            if not hmac.compare_digest(digest.hex(), pairing["hash"]):
                pairing["failures"] = pairing.get("failures", 0) + 1
                self._save_auth(data)
                raise SyncError(401, "invalid pairing code")
            token = secrets.token_urlsafe(32)
            tokens = data.setdefault("tokens", {})
            tokens[hashlib.sha256(token.encode()).hexdigest()] = {
                "client_id": client_id, "device_name": str(device_name),
                "created_at": _now(),
                "expires_at": _now() + TOKEN_TTL_SECONDS}
            del data["pairing"]  # single-use
            self._save_auth(data)
            self._journal_root({"event": "paired",
                                "client_id": client_id})
            return {"token": token, "client_id": client_id,
                    "expires_at": _now() + TOKEN_TTL_SECONDS}

    def authenticate(self, header: Optional[str]) -> Optional[dict]:
        if not header or not header.startswith("Bearer "):
            return None
        token = header[len("Bearer "):].strip()
        if not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        for stored, record in self._auth().get("tokens", {}).items():
            if hmac.compare_digest(digest, stored):
                if record.get("expires_at", 0) < _now():
                    return None
                return record
        return None

    def revoke(self, header: Optional[str]) -> None:
        token = (header or "")[len("Bearer "):].strip()
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            data = self._auth()
            data.get("tokens", {}).pop(digest, None)
            self._save_auth(data)

    # -- projects ----------------------------------------------------
    @staticmethod
    def _check_id(value: Any, field: str) -> str:
        if not isinstance(value, str) or not _ID_RE.match(value) \
                or ".." in value:
            raise SyncError(400, f"{field} must match {_ID_RE.pattern}")
        return value

    @staticmethod
    def _derive_id(name: str) -> str:
        """Safe project id from any valid display name.

        Long names are truncated (with a hash suffix so two long
        names sharing a prefix do not collide) and dot runs are
        collapsed, instead of failing the id check with a 400."""
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip())
        slug = re.sub(r"\.{2,}", ".", slug).strip("-._")
        digest = hashlib.sha256(name.strip().encode()).hexdigest()[:8]
        if not slug:
            return f"project-{digest}"
        if len(slug) > 64:
            slug = slug[:55].strip("-._") + "-" + digest
        return slug

    def _project_dir(self, project_id: str) -> Path:
        self._check_id(project_id, "project id")
        return self.projects_dir / project_id

    def _sync_state(self, project_dir: Path) -> dict:
        state = _read_json(project_dir / "sync.json", {})
        if not isinstance(state, dict) or "revision" not in state:
            raise SyncError(404, "project not found")
        return state

    def _manifest(self, project_dir: Path) -> dict:
        manifest = _read_json(project_dir / MANIFEST_NAME, None)
        if manifest is None:
            raise SyncError(404, "project not found")
        return migrate_manifest(manifest)

    def _write_project(self, project_dir: Path, manifest: dict,
                       state: dict, event: str) -> dict:
        self._journal(project_dir, {
            "event": event + ":intent", "revision": state["revision"],
            "content_hash": manifest["content_hash"]})
        _atomic_json(project_dir / MANIFEST_NAME, manifest)
        _atomic_json(project_dir / "sync.json", state)
        self._journal(project_dir, {"event": event + ":done",
                                    "revision": state["revision"]})
        return self._project_payload(project_dir, manifest, state)

    def _project_payload(self, project_dir: Path,
                         manifest: Optional[dict] = None,
                         state: Optional[dict] = None) -> dict:
        manifest = manifest or self._manifest(project_dir)
        state = state or self._sync_state(project_dir)
        return {"id": project_dir.name, "revision": state["revision"],
                "vector": state.get("vector", {}),
                "updated_at": state.get("updated_at"),
                "updated_by": state.get("updated_by"),
                "manifest": manifest}

    def list_projects(self) -> list[dict]:
        out = []
        for project_dir in sorted(self.projects_dir.iterdir()):
            if not (project_dir / MANIFEST_NAME).exists():
                continue
            try:
                payload = self._project_payload(project_dir)
                project = payload["manifest"]["project"]
                metadata = project.get("metadata")
                status = metadata.get("status", "draft") \
                    if isinstance(metadata, dict) else "draft"
                entry = {"id": payload["id"],
                         "name": project.get("name"),
                         "dimension": project.get("dimension"),
                         "revision": payload["revision"],
                         "vector": payload["vector"],
                         "updated_at": payload["updated_at"],
                         "content_hash":
                             payload["manifest"]["content_hash"],
                         "status": status}
            except (SyncError, AttributeError, TypeError, ValueError,
                    KeyError):
                # One malformed project on disk must never take the
                # whole list (and health, which counts it) down.
                continue
            out.append(entry)
        return out

    def create_project(self, body: dict, client_id: str) -> dict:
        with self.lock:
            if "manifest" in body:
                manifest = migrate_manifest(body["manifest"])
                default_id = self._derive_id(manifest["project"]["name"])
            else:
                name = body.get("name")
                if not isinstance(name, str) or not name.strip():
                    raise SyncError(400, "create needs a name or a manifest")
                dim=body.get("dimension", "3d")
                if dim not in ("2d","3d","hybrid"): raise SyncError(400,"dimension must be 2d, 3d or hybrid")
                try: fps=float(body.get("fps",24.0)); dur=float(body.get("duration",4.0))
                except (TypeError,ValueError): raise SyncError(400,"fps/duration must be numeric")
                if isinstance(body.get("fps"),bool) or isinstance(body.get("duration"),bool) or not math.isfinite(fps) or not math.isfinite(dur) or fps<=0 or dur<=0: raise SyncError(400,"fps/duration must be finite and > 0")
                manifest = minimal_manifest(name.strip(), dim, fps, dur)
                default_id = self._derive_id(name)
            project_id = self._check_id(body.get("id") or default_id,
                                        "project id")
            project_dir = self._project_dir(project_id)
            if (project_dir / MANIFEST_NAME).exists():
                raise SyncError(409, f"project {project_id!r} already "
                                     "exists; open it instead of "
                                     "overwriting")
            # A brand-new project has no uploaded asset files yet,
            # so a manifest referencing external assets would
            # dangle.  Create minimal, upload the files, then push
            # (client.create_with_external_assets does exactly that).
            self._verify_external_assets(project_dir,
                                         manifest["project"])
            project_dir.mkdir(parents=True, exist_ok=True)
            (project_dir / "exports").mkdir(exist_ok=True)
            state = {"revision": 1, "vector": {client_id: 1},
                     "updated_at": _now(), "updated_by": client_id}
            return self._write_project(project_dir, manifest, state,
                                       "create")

    def open_project(self, project_id: str) -> dict:
        return self._project_payload(self._project_dir(project_id))

    def pull(self, project_id: str, since: Optional[int]) -> dict:
        payload = self.open_project(project_id)
        if since is not None and since >= payload["revision"]:
            return {"id": project_id, "revision": payload["revision"],
                    "vector": payload["vector"], "up_to_date": True}
        payload["up_to_date"] = False
        return payload

    def _check_base(self, project_dir: Path, body: dict,
                    client_manifest: Optional[dict]) -> dict:
        state = self._sync_state(project_dir)
        base = body.get("base_revision")
        if isinstance(base, bool) or not isinstance(base, int):
            raise SyncError(400, "base_revision (integer) is required; "
                                 "pull first, edit, then push")
        if base != state["revision"]:
            conflict_id = uuid.uuid4().hex[:12]
            conflict = {
                "conflict_id": conflict_id, "at": _now(),
                "base_revision": base,
                "server_revision": state["revision"],
                "server_manifest": self._manifest(project_dir),
                "client_manifest": client_manifest,
                "client_id": body.get("client_id")}
            _atomic_json(project_dir / "conflicts" /
                         f"{conflict_id}.json", conflict)
            self._journal(project_dir, {"event": "conflict",
                                        "conflict_id": conflict_id,
                                        "base_revision": base,
                                        "server_revision":
                                            state["revision"]})
            raise SyncError(
                409, "sync conflict: the project changed on the "
                     "workstation since your base revision; both "
                     "revisions are preserved, nothing overwritten",
                {"conflict_id": conflict_id,
                 "server_revision": state["revision"],
                 "server_manifest": conflict["server_manifest"],
                 "client_manifest": client_manifest,
                 "vector": state.get("vector", {})})
        return state

    def _bump(self, state: dict, client_id: str) -> dict:
        vector = dict(state.get("vector", {}))
        vector[client_id] = vector.get(client_id, 0) + 1
        return {"revision": state["revision"] + 1, "vector": vector,
                "updated_at": _now(), "updated_by": client_id}

    def push(self, project_id: str, body: dict, client_id: str) -> dict:
        if "manifest" not in body:
            raise SyncError(400, "push needs a manifest")
        manifest = migrate_manifest(body["manifest"])
        with self.lock:
            project_dir = self._project_dir(project_id)
            # Conflict first: a stale base is preserved under
            # conflicts/ even if its external assets are not all
            # uploaded yet.  Then the integrity gate: every
            # external-asset ref must already be present and
            # hash-verified on the server, or nothing is stored
            # and the revision does not move (upload, then retry
            # the same push).
            state = self._check_base(project_dir, body, manifest)
            verified = self._verify_external_assets(
                project_dir, manifest["project"])
            if verified["count"]:
                self._journal(project_dir, {
                    "event": "external_assets.verified", **verified})
            return self._write_project(
                project_dir, manifest, self._bump(state, client_id),
                "push")

    # -- lightweight edit patch --------------------------------------
    def patch(self, project_id: str, body: dict, client_id: str) -> dict:
        """Apply small edits (keyframe / shot / status / timeline) to
        the manifest server-side, so a phone never re-uploads the
        whole project.  Same base-revision conflict rule as push."""
        ops = body.get("ops")
        if not isinstance(ops, list) or not ops:
            raise SyncError(400, "patch needs a non-empty ops list")
        with self.lock:
            project_dir = self._project_dir(project_id)
            current = self._manifest(project_dir)
            state = self._check_base(project_dir, body, None)
            project = json.loads(json.dumps(current["project"]))
            for op in ops:
                self._apply_op(project, op)
            manifest = migrate_manifest(
                {"format": MANIFEST_FORMAT, "version": MANIFEST_VERSION,
                 "project": project})
            # Same integrity gate as push: a patch must not leave
            # the stored manifest referencing missing/corrupt
            # external assets.
            self._verify_external_assets(project_dir,
                                         manifest["project"])
            return self._write_project(
                project_dir, manifest, self._bump(state, client_id),
                "patch")

    @staticmethod
    def _op_number(op: dict, field: str) -> float:
        value = op.get(field)
        if not _is_number(value):
            raise SyncError(
                400, f"{op.get('op')} needs a finite numeric {field}")
        return float(value)

    @staticmethod
    def _motion_tracks(motion: dict, channel: Any) -> list:
        if not isinstance(channel, str) or not channel:
            raise SyncError(400, "keyframe op needs a channel")
        tracks = motion.get("tracks", {})
        if not isinstance(tracks, dict):
            raise SyncError(422, "stored motion tracks are malformed")
        keys = tracks.get(channel, [])
        if not isinstance(keys, list) or not all(
                isinstance(k, dict) and _is_number(k.get("time"))
                for k in keys):
            raise SyncError(422, "stored keyframe track is malformed")
        return keys

    @staticmethod
    def _apply_op(project: dict, op: Any) -> None:
        if not isinstance(op, dict) or "op" not in op:
            raise SyncError(400, "each patch op needs an 'op' field")
        kind = op["op"]
        if kind == "keyframe.set":
            motion = next((m for m in project.get("motions", [])
                           if m.get("name") == op.get("motion")), None)
            if motion is None:
                raise SyncError(422, f"unknown motion {op.get('motion')!r}")
            channel = op.get("channel")
            when = SyncStore._op_number(op, "time")
            value = SyncStore._op_number(op, "value")
            interp = op.get("interp", "smooth")
            if when < 0 or not isinstance(interp, str) or not interp:
                raise SyncError(400, "keyframe.set needs time >= 0, a "
                                     "finite value and a string interp")
            existing = SyncStore._motion_tracks(motion, channel)
            keys = [k for k in existing if float(k["time"]) != when]
            keys.append({"time": when, "value": value,
                         "interp": interp})
            keys.sort(key=lambda k: float(k["time"]))
            motion.setdefault("tracks", {})[channel] = keys
            duration = motion.get("duration", 0)
            if when > (float(duration) if _is_number(duration) else 0):
                motion["duration"] = when
        elif kind == "keyframe.delete":
            motion = next((m for m in project.get("motions", [])
                           if m.get("name") == op.get("motion")), None)
            if motion is None:
                raise SyncError(422, f"unknown motion {op.get('motion')!r}")
            channel = op.get("channel")
            when = SyncStore._op_number(op, "time")
            keys = SyncStore._motion_tracks(motion, channel)
            kept = [k for k in keys if float(k["time"]) != when]
            if len(kept) == len(keys):
                raise SyncError(422, "no keyframe at that time/channel")
            if not kept:
                raise SyncError(422, "a track needs at least one key; "
                                     "refusing to empty it")
            motion["tracks"][channel] = kept
        elif kind == "shot.update":
            shots = project.get("director", {}).get("shots", [])
            shot = next((s for s in shots
                         if s.get("id") == op.get("shot_id")), None)
            if shot is None:
                raise SyncError(422, f"unknown shot {op.get('shot_id')!r}")
            fields = op.get("fields")
            if not isinstance(fields, dict) or not fields:
                raise SyncError(400, "shot.update needs fields")
            unknown = set(fields) - _SHOT_PATCH_FIELDS
            if unknown:
                raise SyncError(400, f"shot fields not patchable: "
                                     f"{sorted(unknown)}")
            numeric = {"start", "end", "lens_mm", "lens_end_mm",
                       "eyeline_deg"}
            for field, value in fields.items():
                if field in numeric:
                    if not _is_number(value):
                        raise SyncError(
                            400, f"shot {field} must be a finite number")
                elif field in ("camera_id", "scene_id"):
                    if value is not None and not isinstance(value, str):
                        raise SyncError(
                            400, f"shot {field} must be a string or null")
                elif not isinstance(value, str):
                    raise SyncError(
                        400, f"shot {field} must be a string")
            merged = {**shot, **fields}
            start, end = merged.get("start", 0), merged.get("end", 0)
            if not _is_number(start) or not _is_number(end) \
                    or float(end) <= float(start) or float(start) < 0:
                raise SyncError(
                    422, "shot needs 0 <= start < end (finite numbers)")
            shot.update(fields)
        elif kind == "status.set":
            status = op.get("status")
            if status not in _STATUSES:
                raise SyncError(400, f"status must be one of "
                                     f"{sorted(_STATUSES)}")
            metadata = project.setdefault("metadata", {})
            if not isinstance(metadata, dict):
                raise SyncError(422, "stored metadata is malformed")
            if op.get("shot_id"):
                if not isinstance(op["shot_id"], str):
                    raise SyncError(400, "shot_id must be a string")
                if not isinstance(metadata.get("shot_status", {}),
                                  dict):
                    raise SyncError(
                        422, "stored shot_status is malformed")
                shots = project.get("director", {}).get("shots", [])
                if not any(s.get("id") == op["shot_id"] for s in shots):
                    raise SyncError(422,
                                    f"unknown shot {op['shot_id']!r}")
                metadata.setdefault("shot_status", {})[
                    op["shot_id"]] = status
            else:
                metadata["status"] = status
        elif kind == "timeline.set":
            if "fps" not in op and "duration" not in op:
                raise SyncError(
                    400, "timeline.set needs fps and/or duration")
            caps = {"fps": 1000.0, "duration": 86400.0}
            for field in ("fps", "duration"):
                if field in op:
                    value = SyncStore._op_number(op, field)
                    if value <= 0 or value > caps[field]:
                        raise SyncError(
                            400, f"{field} must be finite, > 0 and "
                                 f"<= {caps[field]:g}")
                    project[field] = value
                    timeline = project.setdefault("timeline", {})
                    if not isinstance(timeline, dict):
                        raise SyncError(
                            422, "stored timeline is malformed")
                    timeline[field] = value
                    if field == "duration":
                        director = project.setdefault("director", {})
                        if not isinstance(director, dict):
                            raise SyncError(
                                422, "stored director is malformed")
                        director["duration"] = value
        elif kind == "project.rename":
            name = op.get("name")
            if not isinstance(name, str) or not name.strip():
                raise SyncError(400, "project.rename needs a name")
            project["name"] = name.strip()
        else:
            raise SyncError(400, f"unknown patch op {kind!r}")

    # -- assets / exports ---------------------------------------------
    def _safe_relpath(self, raw: str) -> Path:
        rel = Path(unquote(raw))
        parts = [p for p in rel.parts if p not in ("", ".")]
        if not parts or rel.is_absolute() or ".." in parts \
                or parts[0] in _RESERVED:
            raise SyncError(400, "invalid or reserved path")
        return Path(*parts)

    @staticmethod
    def _check_sha_header(expected_sha: Optional[str]) -> str:
        if not expected_sha or not re.fullmatch(r"[0-9a-fA-F]{64}",
                                                expected_sha):
            raise SyncError(400, "X-Sha256 header (64 hex) is required "
                                 "for asset upload")
        return expected_sha.lower()

    def _validate_asset_target(self, project_id: str, raw_path: str,
                               expected_sha: Optional[str]
                               ) -> tuple[Path, Path]:
        """Cheap upload validation (sha header shape, project exists,
        safe contained path).  The handler runs this BEFORE streaming
        the body so a doomed upload is rejected without reading it;
        the store re-runs it under the lock at write time."""
        self._check_sha_header(expected_sha)
        project_dir = self._project_dir(project_id)
        self._sync_state(project_dir)  # 404 if unknown project
        rel = self._safe_relpath(raw_path)
        # A symlinked directory (or final component) inside the
        # project must not redirect the write outside it.
        base = project_dir.resolve()
        target = (project_dir / rel).resolve()
        if target == base or not target.is_relative_to(base):
            raise SyncError(
                400, "asset path escapes the project directory")
        return project_dir, rel

    def check_asset_target(self, project_id: str, raw_path: str,
                           expected_sha: Optional[str]) -> None:
        with self.lock:
            self._validate_asset_target(project_id, raw_path,
                                        expected_sha)

    @staticmethod
    def _check_asset_sha(expected_sha: Optional[str],
                         actual: str) -> None:
        expected = SyncStore._check_sha_header(expected_sha)
        if actual != expected:
            raise SyncError(422, "asset sha256 mismatch; nothing stored",
                            {"expected": expected, "actual": actual})

    def put_asset(self, project_id: str, raw_path: str, data: bytes,
                  expected_sha: Optional[str], asset_id: Optional[str],
                  kind: str, client_id: str) -> dict:
        actual = hashlib.sha256(data).hexdigest()
        self._check_asset_sha(expected_sha, actual)
        with self.lock:
            project_dir, rel = self._validate_asset_target(
                project_id, raw_path, expected_sha)
            _atomic_write(project_dir / rel, data)
            return self._finish_asset_put(
                project_dir, rel, actual, len(data), asset_id, kind,
                client_id)

    def put_asset_file(self, project_id: str, raw_path: str,
                       src: Path, size: int, actual_sha: str,
                       expected_sha: Optional[str],
                       asset_id: Optional[str], kind: str,
                       client_id: str) -> dict:
        """Store an asset already streamed to a temp file.  On sha
        mismatch nothing is stored and the caller deletes the temp;
        on success the temp is atomically moved into place."""
        self._check_asset_sha(expected_sha, actual_sha)
        with self.lock:
            project_dir, rel = self._validate_asset_target(
                project_id, raw_path, expected_sha)
            _atomic_move(src, project_dir / rel)
            return self._finish_asset_put(
                project_dir, rel, actual_sha, size, asset_id, kind,
                client_id)

    def _finish_asset_put(self, project_dir: Path, rel: Path,
                          actual: str, size: int,
                          asset_id: Optional[str], kind: str,
                          client_id: str) -> dict:
        # Caller holds self.lock and the file is already in place.
        result = {"path": str(rel).replace(os.sep, "/"),
                  "sha256": actual, "size": size}
        if asset_id:
            manifest = self._manifest(project_dir)
            project = manifest["project"]
            entry = next((a for a in project.setdefault("assets", [])
                          if a.get("id") == asset_id), None)
            if entry is None:
                entry = {"id": asset_id, "kind": kind or "other",
                         "path": result["path"], "sha256": actual,
                         "metadata": {}}
                project["assets"].append(entry)
            else:
                entry.update({"path": result["path"],
                              "sha256": actual,
                              "kind": kind or entry.get("kind",
                                                        "other")})
            manifest = migrate_manifest(
                {"format": MANIFEST_FORMAT,
                 "version": MANIFEST_VERSION, "project": project})
            state = self._sync_state(project_dir)
            payload = self._write_project(
                project_dir, manifest, self._bump(state, client_id),
                "asset")
            result["revision"] = payload["revision"]
        self._journal(project_dir, {"event": "asset.put", **result})
        return result

    def _resolve_file(self, project_id: str, raw_path: str,
                      under: str = "") -> Path:
        project_dir = self._project_dir(project_id)
        self._sync_state(project_dir)
        rel = self._safe_relpath(raw_path) if not under else \
            Path(under) / self._safe_relpath(raw_path)
        # exports/ is reserved for direct asset access but is the
        # explicit root for export downloads.
        target = (project_dir / rel).resolve()
        base = project_dir.resolve()
        if not (target == base
                or str(target).startswith(str(base) + os.sep)) \
                or not target.is_file():
            raise SyncError(404, "file not found")
        return target

    def get_file(self, project_id: str, raw_path: str,
                 under: str = "") -> tuple[bytes, str]:
        target = self._resolve_file(project_id, raw_path, under)
        data = target.read_bytes()
        return data, hashlib.sha256(data).hexdigest()

    def file_download(self, project_id: str, raw_path: str,
                      under: str = "") -> tuple[Path, str, int]:
        """(path, sha256, size) for a streamed download; the file is
        hashed in chunks and never loaded whole."""
        target = self._resolve_file(project_id, raw_path, under)
        digest, size = _sha256_file(target)
        return target, digest, size

    @staticmethod
    def _contained_files(project_dir: Path, base: Path):
        """Regular files under ``base`` whose resolved path stays
        inside both ``base`` and the project.  Symlinks escaping
        either root are skipped, so their size/sha256 never leak;
        a symlinked ``base`` pointing outside yields nothing."""
        project_root = project_dir.resolve()
        base_root = base.resolve()
        if not base.is_dir() or not base_root.is_relative_to(
                project_root):
            return
        for path in sorted(base.rglob("*")):
            if ".tmp-" in path.name or not path.is_file():
                continue
            resolved = path.resolve()
            if resolved.is_relative_to(base_root) \
                    and resolved.is_relative_to(project_root):
                yield path

    def list_files(self, project_id: str, under: str) -> list[dict]:
        project_dir = self._project_dir(project_id)
        self._sync_state(project_dir)
        base = project_dir / under
        out = []
        for path in self._contained_files(project_dir, base):
            digest, size = _sha256_file(path)
            out.append({
                "path": str(path.relative_to(base)).replace(os.sep, "/"),
                "size": size,
                "sha256": digest})
        return out

    def list_assets(self, project_id: str) -> list[dict]:
        manifest = self._manifest(self._project_dir(project_id))
        return manifest["project"].get("assets", [])

    def list_asset_files(self, project_id: str) -> list[dict]:
        """External asset files actually on disk (``assets/`` tree)
        with size + sha256, hashed in chunks.  Clients diff this
        against their manifest refs to skip already-present,
        hash-verified uploads/downloads on retry."""
        return self.list_files(project_id, "assets")

    # -- external asset refs (xsx/project_assets.py contract) -------
    # The server deliberately does not import xsx; this mirrors the
    # ref shape {"asset_ref": "assets/<sha256>.bin", "sha256",
    # "size", "kind", "encoding"} that project_assets produces.
    @staticmethod
    def _external_refs(project: dict) -> list[dict]:
        found: dict[str, dict] = {}

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if "asset_ref" in node:
                    ref = node
                    sha = ref.get("sha256")
                    size = ref.get("size")
                    if not isinstance(ref.get("asset_ref"), str) \
                            or not isinstance(sha, str) \
                            or not re.fullmatch(r"[0-9a-f]{64}", sha) \
                            or ref["asset_ref"] != f"assets/{sha}.bin" \
                            or isinstance(size, bool) \
                            or not isinstance(size, int) or size < 0 \
                            or not isinstance(ref.get("kind"), str) \
                            or ref.get("encoding") not in (
                                "base64", "bytes"):
                        raise SyncError(
                            422, "malformed external asset ref: "
                                 f"{ref!r}; expected asset_ref "
                                 "'assets/<sha256>.bin' with matching "
                                 "sha256, size, kind and encoding")
                    found[ref["asset_ref"]] = ref
                    return
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(project)
        return [found[key] for key in sorted(found)]

    def _verify_external_assets(self, project_dir: Path,
                                project: dict) -> dict:
        """Every external ref must exist under the project with a
        matching size + sha256 (each unique file hashed once, in
        chunks).  Missing/corrupt refs are collected and reported
        together as 422; the caller stores nothing."""
        refs = self._external_refs(project)
        missing, corrupt = [], []
        total = 0
        base = project_dir.resolve()
        for ref in refs:
            target = (project_dir / ref["asset_ref"]).resolve()
            if not target.is_relative_to(base) \
                    or not target.is_file():
                missing.append(ref["asset_ref"])
                continue
            digest, size = _sha256_file(target)
            if size != ref["size"] or digest != ref["sha256"]:
                corrupt.append(ref["asset_ref"])
            else:
                total += size
        if missing or corrupt:
            raise SyncError(
                422, "manifest references external assets that are "
                     "not uploaded (or corrupt) on the server; "
                     "upload the asset files first, then retry the "
                     "same push -- nothing was stored",
                {"missing_assets": missing[:50],
                 "corrupt_assets": corrupt[:50]})
        return {"count": len(refs), "bytes": total}

    # -- preview frames ------------------------------------------------
    def preview_frames(self, project_id: str) -> dict:
        """PNG frame sequences a phone can play: every ``*.png``
        under the project's ``exports/`` and ``renders/`` trees,
        natural-sorted, each with an authenticated download path
        (``/v1/projects/{id}/preview/file/{source}/{path}``)."""
        from urllib.parse import quote
        project_dir = self._project_dir(project_id)
        manifest = self._manifest(project_dir)  # 404 if unknown
        fps = manifest["project"].get("fps", 24.0)
        frames = []
        for source in ("exports", "renders"):
            base = project_dir / source
            for path in self._contained_files(project_dir, base):
                if path.suffix.lower() != ".png":
                    continue
                rel = str(path.relative_to(base)).replace(os.sep, "/")
                digest, size = _sha256_file(path)
                frames.append({
                    "source": source, "path": rel,
                    "download_path":
                        f"/v1/projects/{quote(project_id, safe='')}"
                        f"/preview/file/{source}/"
                        + "/".join(quote(p, safe="")
                                   for p in rel.split("/")),
                    "size": size,
                    "sha256": digest})
        def natural(frame: dict) -> tuple:
            parts = re.split(r"(\d+)", frame["path"])
            return (0 if frame["source"] == "exports" else 1,
                    [int(p) if p.isdigit() else p for p in parts])
        frames.sort(key=natural)
        return {"project_id": project_id, "fps": fps, "frames": frames}

    def _resolve_preview_file(self, project_id: str, source: str,
                              raw_path: str) -> Path:
        if source not in ("exports", "renders"):
            raise SyncError(404, "file not found")
        project_dir = self._project_dir(project_id)
        self._sync_state(project_dir)
        rel = self._safe_relpath(raw_path)
        if rel.suffix.lower() != ".png":
            raise SyncError(404, "file not found")
        base = (project_dir / source).resolve()
        target = (base / rel).resolve()
        if not base.is_relative_to(project_dir.resolve()) \
                or not target.is_relative_to(base) \
                or target == base or not target.is_file():
            raise SyncError(404, "file not found")
        return target

    def preview_file(self, project_id: str, source: str,
                     raw_path: str) -> tuple[bytes, str]:
        target = self._resolve_preview_file(project_id, source,
                                            raw_path)
        data = target.read_bytes()
        return data, hashlib.sha256(data).hexdigest()

    def preview_download(self, project_id: str, source: str,
                         raw_path: str) -> tuple[Path, str, int]:
        target = self._resolve_preview_file(project_id, source,
                                            raw_path)
        digest, size = _sha256_file(target)
        return target, digest, size

    # -- render jobs ---------------------------------------------------
    def _jobs_path(self, project_dir: Path) -> Path:
        return project_dir / "renders" / "jobs.json"

    def _jobs(self, project_dir: Path) -> list[dict]:
        jobs = _read_json(self._jobs_path(project_dir), [])
        return jobs if isinstance(jobs, list) else []

    def _save_jobs(self, project_dir: Path, jobs: list[dict]) -> None:
        _atomic_json(self._jobs_path(project_dir), jobs)

    def trigger_render(self, project_id: str, body: dict,
                       client_id: str) -> dict:
        # Validate EVERYTHING before the job is persisted: a bad
        # request must not leave a queued job behind.
        kind = body.get("kind", "preview")
        if kind not in ("preview", "final"):
            raise SyncError(400, "render kind must be preview or final")
        frame_start = body.get("frame_start", 1)
        frame_end = body.get("frame_end", frame_start)
        if isinstance(frame_start, bool) \
                or isinstance(frame_end, bool) \
                or not isinstance(frame_start, int) \
                or not isinstance(frame_end, int):
            raise SyncError(400, "frames must be integers")
        if frame_start < 1 or frame_end < frame_start \
                or frame_end > MAX_FRAME_NUMBER \
                or frame_end - frame_start + 1 > MAX_RENDER_FRAMES:
            raise SyncError(
                400, f"need 1 <= frame_start <= frame_end <= "
                     f"{MAX_FRAME_NUMBER} and at most "
                     f"{MAX_RENDER_FRAMES} frames per job")
        scene = body.get("scene")
        if scene is not None and (not isinstance(scene, str)
                                  or len(scene) > 200):
            raise SyncError(400, "scene must be a string (<= 200 chars)")
        blend_path = body.get("blend_path")
        if blend_path is not None:
            if not isinstance(blend_path, str) or not blend_path \
                    or not blend_path.lower().endswith(".blend"):
                raise SyncError(
                    400, "blend_path must be a .blend path string")
            self._safe_relpath(blend_path)  # reserved/traversal check
        with self.lock:
            project_dir = self._project_dir(project_id)
            self._sync_state(project_dir)
            if blend_path is not None:
                target = (project_dir / blend_path).resolve()
                if not target.is_relative_to(project_dir.resolve()):
                    raise SyncError(
                        400, "blend_path escapes the project directory")
            job = {"id": uuid.uuid4().hex[:12], "project_id": project_id,
                   "kind": kind, "frame_start": frame_start,
                   "frame_end": frame_end,
                   "scene": scene,
                   "blend_path": blend_path,
                   "status": "queued", "queued_at": _now(),
                   "queued_by": client_id, "started_at": None,
                   "finished_at": None, "detail": None}
            jobs = self._jobs(project_dir)
            jobs.append(job)
            self._save_jobs(project_dir, jobs)
            self._journal(project_dir, {"event": "render.queued",
                                        "job": job["id"]})
        self._maybe_execute(project_dir, job)
        return self.get_render(project_id, job["id"])

    def _maybe_execute(self, project_dir: Path, job: dict) -> None:
        """Execution hooks: an in-process callback (tests / embedding)
        wins; else a configured Blender executable + an existing
        .blend in the project runs the add-on render queue.  With
        neither, the job honestly stays ``queued`` for the
        workstation operator -- it is never faked as done."""
        executor = self.render_executor
        blend = None
        if executor is None and self.blender_exe:
            candidate = job.get("blend_path") or "scene.blend"
            if not isinstance(candidate, str):
                return
            try:
                path = project_dir / self._safe_relpath(candidate) \
                    if candidate != "scene.blend" else \
                    project_dir / "scene.blend"
            except SyncError:
                return
            if path.is_file() and path.resolve().is_relative_to(
                    project_dir.resolve()):
                blend = str(path)
            else:
                return
        if executor is None and blend is None:
            return
        cancel = threading.Event()
        self._cancel_events[job["id"]] = cancel

        def run() -> None:
            self._update_job(project_dir, job["id"],
                             status="running", started_at=_now())
            detail, status = None, "done"
            try:
                if executor is not None:
                    detail = executor(dict(job), project_dir, cancel)
                else:
                    argv = blender_render_command(self.blender_exe, blend,
                                                  job)
                    proc = subprocess.Popen(
                        argv, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)
                    self._processes[job["id"]] = proc
                    out, _ = proc.communicate()
                    detail = {"argv": argv, "returncode": proc.returncode,
                              "output_tail": (out or "")[-2000:]}
                    if proc.returncode != 0:
                        status = "failed"
            except Exception as exc:  # executor failure is job data
                status, detail = "failed", {"error": str(exc)}
            if cancel.is_set():
                status = "cancelled"
            self._update_job(project_dir, job["id"], status=status,
                             finished_at=_now(), detail=detail)
            self._cancel_events.pop(job["id"], None)
            self._processes.pop(job["id"], None)

        threading.Thread(target=run, daemon=True,
                         name=f"xsx-render-{job['id']}").start()

    def _update_job(self, project_dir: Path, job_id: str,
                    **fields: Any) -> Optional[dict]:
        with self.lock:
            jobs = self._jobs(project_dir)
            for job in jobs:
                if job["id"] == job_id:
                    job.update(fields)
                    self._save_jobs(project_dir, jobs)
                    return job
        return None

    def list_renders(self, project_id: str) -> list[dict]:
        project_dir = self._project_dir(project_id)
        self._sync_state(project_dir)
        return self._jobs(project_dir)

    def get_render(self, project_id: str, job_id: str) -> dict:
        for job in self.list_renders(project_id):
            if job["id"] == job_id:
                return job
        raise SyncError(404, "render job not found")

    def cancel_render(self, project_id: str, job_id: str) -> dict:
        project_dir = self._project_dir(project_id)
        job = self.get_render(project_id, job_id)
        if job["status"] in ("done", "failed", "cancelled",
                             "interrupted"):
            raise SyncError(409, f"job already {job['status']}")
        event = self._cancel_events.get(job_id)
        if event is not None:
            event.set()
        proc = self._processes.get(job_id)
        if proc is not None and proc.poll() is None:
            proc.terminate()
        updated = self._update_job(
            project_dir, job_id,
            status="cancelled" if job["status"] == "queued"
            else "cancelling",
            finished_at=_now() if job["status"] == "queued" else None)
        self._journal(project_dir, {"event": "render.cancel",
                                    "job": job_id})
        return updated or job


# ---------------------------------------------------------------- http
class SyncServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store: SyncStore, mode: str):
        self.store = store
        self.mode = mode  # https | localhost-dev-http | insecure-lan-http
        super().__init__(address, _Handler)


class _Handler(BaseHTTPRequestHandler):
    server: SyncServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep tokens/paths out of logs
        pass

    # -- plumbing ------------------------------------------------------
    def _send_headers(self, status: int, length: int,
                      content_type: str,
                      headers: Optional[dict] = None) -> None:
        # An unconsumed body too large to drain means this
        # connection cannot be reused safely; say so explicitly.
        if not getattr(self, "_body_consumed", True) \
                and getattr(self, "_request_length", 0) > MAX_DRAIN_BYTES:
            self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _send(self, status: int, body: bytes,
              content_type: str = "application/json",
              headers: Optional[dict] = None) -> None:
        self._send_headers(status, len(body), content_type, headers)
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, status: int, path: Path, size: int,
                   content_type: str,
                   headers: Optional[dict] = None) -> None:
        """Stream a download in bounded chunks; a multi-GB asset or
        export is never loaded into memory to serve it."""
        handle = open(path, "rb")  # fail before headers, not after
        with handle:
            self._send_headers(status, size, content_type, headers)
            if self.command == "HEAD":
                return
            remaining = size
            while remaining > 0:
                chunk = handle.read(min(BODY_CHUNK_BYTES, remaining))
                if not chunk:  # file shrank mid-send; stop cleanly
                    self.close_connection = True
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _json(self, status: int, obj: Any) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode())

    def _error(self, exc: SyncError) -> None:
        self._json(exc.status, {"error": str(exc), **exc.payload})

    def _stream_body(self, limit: int,
                     sink: Callable[[bytes], None]) -> int:
        """Stream the request body to ``sink`` under a hard cap and
        a per-read stall timeout.  Oversize is rejected before (or
        the moment) the cap is crossed, never after loading it."""
        length = getattr(self, "_request_length", None)
        if length is None:  # defensive; _route validates it first
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise SyncError(400, "invalid Content-Length")
            if length < 0:
                raise SyncError(400, "invalid Content-Length")
        try:
            self.connection.settimeout(BODY_READ_TIMEOUT_SECONDS)
        except OSError:
            pass
        try:
            total = stream_request_body(self.rfile, length, limit,
                                        sink)
        except SyncError:
            # 413: unread body remains; 400 truncated: peer is gone.
            # Either way this connection cannot be reused.
            self.close_connection = True
            raise
        except TimeoutError:
            self.close_connection = True
            raise SyncError(408, "request body read timed out")
        except OSError:
            self.close_connection = True
            raise SyncError(400, "request body read failed")
        finally:
            try:
                self.connection.settimeout(None)
            except OSError:
                pass
        self._body_consumed = True
        return total

    def _body(self, limit: Optional[int] = None) -> bytes:
        # JSON bodies accumulate in bounded chunks; the 16 MiB cap
        # is enforced during the read, so the buffer can never grow
        # past it.  (Assets use _body_to_tempfile instead.)
        if limit is None:
            limit = MAX_JSON_BYTES
        chunks: list[bytes] = []
        self._stream_body(limit, chunks.append)
        return b"".join(chunks)

    def _body_to_tempfile(self, limit: int) -> tuple[Path, int, str]:
        """Stream the body to a private temp file under the store
        root (same filesystem as projects, so the final move is an
        atomic replace; the *.tmp-* name means crash leftovers are
        removed by SyncStore recovery).  Returns (path, size,
        sha256); the caller owns deleting the temp.  Any failure
        deletes it here."""
        upload_dir = self.server.store.root / ".uploads"
        tmp = upload_dir / ("upload.tmp-" + uuid.uuid4().hex)
        digest = hashlib.sha256()
        try:
            upload_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                         0o600)
        except OSError:
            raise SyncError(507, "insufficient storage for upload")
        try:
            with os.fdopen(fd, "wb") as handle:
                def sink(chunk: bytes) -> None:
                    digest.update(chunk)
                    try:
                        handle.write(chunk)
                    except OSError:
                        raise SyncError(
                            507, "insufficient storage for upload")
                size = self._stream_body(limit, sink)
                try:
                    handle.flush()
                    os.fsync(handle.fileno())
                except OSError:
                    raise SyncError(
                        507, "insufficient storage for upload")
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return tmp, size, digest.hexdigest()

    def _drain_unconsumed_body(self) -> None:
        """Keep-alive safety: a body the handler never read (early
        401/404/413, body on a GET, ...) must not be parsed as the
        next request.  Drain small bodies; close on large ones."""
        if getattr(self, "_body_consumed", True) \
                or self.close_connection:
            return
        remaining = getattr(self, "_request_length", 0)
        if remaining <= 0:
            self._body_consumed = True
            return
        if remaining > MAX_DRAIN_BYTES:
            self.close_connection = True
            return
        try:
            self.connection.settimeout(10)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    self.close_connection = True
                    return
                remaining -= len(chunk)
            self._body_consumed = True
        except OSError:
            self.close_connection = True
        finally:
            try:
                self.connection.settimeout(None)
            except OSError:
                pass

    def _json_body(self) -> dict:
        raw = self._body()
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SyncError(400, "body must be valid JSON")
        if not isinstance(data, dict):
            raise SyncError(400, "body must be a JSON object")
        return data

    def _require_auth(self) -> dict:
        record = self.server.store.authenticate(
            self.headers.get("Authorization"))
        if record is None:
            raise SyncError(401, "authentication required: pair with "
                                 "the workstation and send "
                                 "Authorization: Bearer <token>")
        return record

    # -- routing ---------------------------------------------------------
    def _route(self) -> None:
        self._body_consumed = False
        self._request_length = 0
        raw_length = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding") is not None:
            self.close_connection = True
            self._error(SyncError(
                400, "Transfer-Encoding is not supported; "
                     "send Content-Length"))
            return
        if raw_length is not None:
            if not re.fullmatch(r"[0-9]+", raw_length.strip()):
                self.close_connection = True
                self._error(SyncError(400, "invalid Content-Length"))
                return
            self._request_length = int(raw_length.strip())
        if self._request_length == 0:
            self._body_consumed = True
        try:
            self._route_inner()
        finally:
            self._drain_unconsumed_body()

    def _route_inner(self) -> None:
        store = self.server.store
        parsed = urlparse(self.path)
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        method = self.command
        try:
            if parts == ["v1", "pair"] and method == "POST":
                body = self._json_body()
                self._json(200, store.pair(
                    body.get("code"), body.get("client_id", ""),
                    body.get("device_name", "")))
                return
            # Everything below requires a bearer token.  No exceptions:
            # health, projects, assets, renders and exports alike.
            auth = self._require_auth()
            client_id = auth["client_id"]
            if parts == ["v1", "health"] and method == "GET":
                self._json(200, {
                    "ok": True, "service": "xsx-sync",
                    "version": SERVER_VERSION, "mode": self.server.mode,
                    "manifest_version": MANIFEST_VERSION,
                    "client_id": client_id,
                    "projects": len(store.list_projects())})
            elif parts == ["v1", "auth", "revoke"] and method == "POST":
                store.revoke(self.headers.get("Authorization"))
                self._json(200, {"revoked": True})
            elif parts == ["v1", "projects"] and method == "GET":
                self._json(200, {"projects": store.list_projects()})
            elif parts == ["v1", "projects"] and method == "POST":
                self._json(201, store.create_project(self._json_body(),
                                                     client_id))
            elif len(parts) >= 3 and parts[:2] == ["v1", "projects"]:
                self._project_route(parts[2], parts[3:], method, query,
                                    client_id)
            else:
                raise SyncError(404, "unknown endpoint")
        except SyncError as exc:
            self._error(exc)
        except BrokenPipeError:
            pass
        except Exception as exc:  # loud, but never leak a stack to LAN
            self._error(SyncError(500, f"internal error: {exc}"))

    def _project_route(self, project_id: str, rest: list[str],
                       method: str, query: dict, client_id: str) -> None:
        store = self.server.store
        if not rest and method == "GET":
            self._json(200, store.open_project(project_id))
        elif rest == ["sync"] and method == "GET":
            since = query.get("since")
            if since is not None and not re.fullmatch(r"-?[0-9]+",
                                                      since):
                raise SyncError(400, "since must be an integer revision")
            self._json(200, store.pull(
                project_id, int(since) if since is not None else None))
        elif rest == ["sync"] and method == "PUT":
            self._json(200, store.push(project_id, self._json_body(),
                                       client_id))
        elif rest == ["patch"] and method == "POST":
            self._json(200, store.patch(project_id, self._json_body(),
                                        client_id))
        elif rest == ["assets"] and method == "GET":
            self._json(200, {"assets": store.list_assets(project_id)})
        elif rest == ["asset-files"] and method == "GET":
            self._json(200,
                       {"files": store.list_asset_files(project_id)})
        elif len(rest) >= 2 and rest[0] == "assets" and method == "PUT":
            raw_path = "/".join(rest[1:])
            expected_sha = self.headers.get("X-Sha256")
            # Auth already passed; reject a bad sha header, unknown
            # project or unsafe path before reading any body bytes,
            # then stream to a temp file (never whole in memory).
            store.check_asset_target(project_id, raw_path,
                                     expected_sha)
            tmp, size, actual_sha = self._body_to_tempfile(
                MAX_ASSET_BYTES)
            try:
                self._json(200, store.put_asset_file(
                    project_id, raw_path, tmp, size, actual_sha,
                    expected_sha, query.get("asset_id"),
                    query.get("kind", "other"), client_id))
            finally:
                tmp.unlink(missing_ok=True)
        elif len(rest) >= 2 and rest[0] == "assets" \
                and method in ("GET", "HEAD"):
            # HEAD = presence/integrity probe for resumable sync:
            # X-Sha256 + Content-Length, no body (_send_file
            # suppresses it), so a client can skip re-uploading an
            # already-present hash-verified asset.
            path, digest, size = store.file_download(
                project_id, "/".join(rest[1:]))
            self._send_file(200, path, size,
                            "application/octet-stream",
                            {"X-Sha256": digest})
        elif rest == ["renders"] and method == "GET":
            self._json(200, {"renders": store.list_renders(project_id)})
        elif rest == ["renders"] and method == "POST":
            self._json(202, store.trigger_render(
                project_id, self._json_body(), client_id))
        elif len(rest) == 2 and rest[0] == "renders" and method == "GET":
            self._json(200, store.get_render(project_id, rest[1]))
        elif len(rest) == 3 and rest[0] == "renders" \
                and rest[2] == "cancel" and method == "POST":
            self._json(200, store.cancel_render(project_id, rest[1]))
        elif rest == ["preview", "frames"] and method == "GET":
            self._json(200, store.preview_frames(project_id))
        elif len(rest) >= 4 and rest[:2] == ["preview", "file"] \
                and method == "GET":
            path, digest, size = store.preview_download(
                project_id, rest[2], "/".join(rest[3:]))
            self._send_file(200, path, size, "image/png",
                            {"X-Sha256": digest})
        elif rest == ["exports"] and method == "GET":
            self._json(200, {"exports": store.list_files(project_id,
                                                         "exports")})
        elif len(rest) >= 2 and rest[0] == "exports" and method == "GET":
            path, digest, size = store.file_download(
                project_id, "/".join(rest[1:]), under="exports")
            self._send_file(200, path, size,
                            "application/octet-stream",
                            {"X-Sha256": digest})
        else:
            raise SyncError(404, "unknown endpoint")

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _route


def make_tls_context(cert: Optional[str],
                     key: Optional[str]) -> Optional[ssl.SSLContext]:
    if bool(cert) != bool(key):
        raise SystemExit("--tls-cert and --tls-key must be given together")
    if not cert:
        return None
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return context


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def serve(host: str = "127.0.0.1", port: int = 8765,
          root: Path | str = "xsx-sync-data",
          pairing_code: Optional[str] = None,
          tls_cert: Optional[str] = None,
          tls_key: Optional[str] = None,
          allow_insecure_lan: bool = False,
          blender_exe: Optional[str] = None,
          render_executor: Optional[Callable] = None,
          ) -> tuple[SyncServer, str]:
    """Build (but do not start) a server; returns (server, pairing
    code shown to the operator).  Caller runs serve_forever()."""
    context = make_tls_context(tls_cert, tls_key)
    if context is not None:
        mode = "https"
    elif host in _LOOPBACK:
        mode = "localhost-dev-http"
    elif allow_insecure_lan:
        mode = "insecure-lan-http"
    else:
        raise SystemExit(
            f"refusing to bind {host} over plain HTTP: pass "
            "--tls-cert/--tls-key for HTTPS, bind 127.0.0.1 for "
            "localhost dev, or explicitly pass --allow-insecure-lan "
            "(tokens would cross the LAN in clear text)")
    store = SyncStore(root, render_executor=render_executor,
                      blender_exe=blender_exe)
    code = pairing_code or "".join(
        secrets.choice("0123456789") for _ in range(8))
    store.set_pairing_code(code)
    server = SyncServer((host, port), store, mode)
    if context is not None:
        server.socket = context.wrap_socket(server.socket,
                                            server_side=True)
    return server, code


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        prog="xsx-sync",
        description="XSX Studio authenticated workstation sync server")
    parser.add_argument("--host", default="127.0.0.1",
                        help="bind address (default loopback dev mode)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--root", default="xsx-sync-data",
                        help="data directory (projects, auth hashes)")
    parser.add_argument("--pairing-code",
                        help="pairing code to offer (default: generated "
                             "and printed once)")
    parser.add_argument("--tls-cert", help="HTTPS certificate PEM")
    parser.add_argument("--tls-key", help="HTTPS private key PEM")
    parser.add_argument("--allow-insecure-lan", action="store_true",
                        help="DANGEROUS: plain HTTP on a LAN address")
    parser.add_argument("--blender-exe",
                        help="Blender executable for render jobs "
                             "(runs the add-on render queue)")
    args = parser.parse_args(argv)
    server, code = serve(args.host, args.port, args.root,
                         pairing_code=args.pairing_code,
                         tls_cert=args.tls_cert, tls_key=args.tls_key,
                         allow_insecure_lan=args.allow_insecure_lan,
                         blender_exe=args.blender_exe)
    scheme = "https" if server.mode == "https" else "http"
    print(f"XSX sync server {SERVER_VERSION} mode={server.mode} "
          f"{scheme}://{args.host}:{server.server_address[1]}")
    if server.mode != "https":
        print("WARNING: plain HTTP -- "
              + ("localhost dev mode only, do not expose this port"
                 if server.mode == "localhost-dev-http" else
                 "INSECURE LAN MODE, tokens are in clear text"))
    print(f"Pairing code (single-use, expires in "
          f"{PAIRING_TTL_SECONDS // 60} min): {code}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
