"""Authenticated local RPC between XSX Studio desktop and Blender.

This file is intentionally duplicated byte-for-byte at
``xsx/blender_ipc.py`` (desktop / core side) and
``studio_addon/xsx_studio/ipc_protocol.py`` (Blender add-on side): the
add-on ships as a standalone zip inside Blender where the ``xsx``
package may not exist, and the desktop must not import the add-on.
``tests/test_blender_ipc.py`` asserts the two copies stay identical and
that a client from one copy talks to a server from the other.
Edit both copies together (copy one over the other).

Security model -- there is no unauthenticated socket:

* The server binds loopback only (127.0.0.1 / ::1); any other host is
  refused at construction, before a socket exists.
* Every server start mints a fresh random session token
  (``secrets.token_urlsafe(32)``).  The token is never sent on the
  wire: the server issues a random nonce challenge and the client
  answers with HMAC-SHA256(token, nonce), compared in constant time.
  One failed proof closes the connection.
* The token reaches the desktop only through a session file written
  atomically with owner-only permissions (0600 on POSIX) in a
  per-user temp directory.  It is never stored in a .blend, a project
  manifest, or an environment variable by this module.
* Commands are a fixed allowlist (``COMMANDS``) with per-command
  parameter validation; unknown commands and smuggled parameter keys
  are rejected before any handler runs.  One command, ``code.execute``,
  runs user Python on the live scene (the studio code runner) -- it
  exists because the desktop is the user's own tool, it is reachable
  only after HMAC authentication, and it additionally requires an
  explicit ``confirm=true`` and a size-capped source.  Treat the
  session token accordingly: whoever holds it controls Blender,
  which is why it never leaves the owner-only session file.
* Frames are length-prefixed JSON with a hard size cap, and every
  socket operation has a timeout, so a stalled peer cannot wedge the
  server or the client.

Wire format: 4-byte big-endian length + UTF-8 JSON object.
Handshake: server -> challenge, client -> auth proof,
server -> auth_ok (with the command list) or error + close.
Then request/response pairs correlated by ``id``.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import tempfile
import threading
import time
import uuid

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 1 << 20          # 1 MiB hard cap per frame
MAX_SELECTION = 1000
AUTH_TIMEOUT = 5.0
DEFAULT_CALL_TIMEOUT = 30.0
_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

# The complete command allowlist.  Anything else is rejected before it
# reaches a handler, on both sides.
COMMANDS = frozenset({
    "ping",
    "status",
    "project.open",
    "project.save",
    "project.reload",
    "selection.get",
    "selection.set",
    "sync.get_state",
    "sync.apply_state",
    "render.start",
    "render.status",
    "render.cancel",
    "recovery.status",
    "recovery.restore",
    # scene objects: inspect / add / transform / organize
    "object.list",
    "object.inspect",
    "object.add",
    "object.transform",
    "object.organize",
    "object.delete",
    # character + rig workflow
    "character.create",
    "rig.create",
    "rig.ik_fk",
    "rig.attach_prop",
    "shapekey.list",
    "shapekey.add",
    "shapekey.set",
    # camera / shots / look
    "camera.create",
    "shot.list",
    "shot.create",
    "shot.activate",
    "material.apply",
    "lighting.apply",
    "light.add",
    # timeline + code + simulation + assets
    "timeline.get",
    "timeline.set",
    "code.execute",
    "simulation.apply",
    "simulation.bake",
    "asset.import",
})

# Enum vocabularies shared by validation (desktop) and the add-on
# handlers; keep in sync with studio_addon/xsx_studio modules.
OBJECT_KINDS = ("CUBE", "SPHERE", "CYLINDER", "CONE", "TORUS", "PLANE",
                "EMPTY", "CAMERA", "LIGHT")
RIG_KINDS = ("HUMANOID", "QUADRUPED", "BIRD", "MECHANICAL", "CUSTOM")
MATERIAL_PRESETS = ("REALISTIC_PBR", "SKIN", "ANIME_TOON", "FLAT_MOTION",
                    "PRODUCT_GLOSS", "SCIFI_EMISSIVE", "CLAY", "FELT",
                    "METAL", "GLASS", "WOOD", "FOLIAGE")
LIGHTING_PRESETS = ("THREE_POINT", "PRODUCT_STUDIO", "DAYLIGHT",
                    "NIGHT_NEON", "FLAT_MOTION", "DRAMATIC")
LIGHT_KINDS = ("AREA", "POINT", "SUN", "SPOT")
SIM_KINDS = ("rigid", "cloth", "hair", "particles", "wind",
             "collision", "soft")
# simulation.apply settings allowlist per kind (operator property
# names in studio_addon/xsx_studio/simulation_ops.py; wind is a
# force-field empty created by the handler).
SIM_SETTING_KEYS = {
    "rigid": frozenset({
        "body_type", "mass", "friction", "restitution",
        "collision_shape", "linear_damping", "angular_damping",
        "collision_margin", "kinematic", "start_deactivated"}),
    "cloth": frozenset({
        "quality", "mass", "tension_stiffness", "compression_stiffness",
        "shear_stiffness", "bending_stiffness", "air_damping",
        "pin_group", "self_collision", "collision_quality"}),
    "hair": frozenset({
        "count", "length", "segments", "children", "child_length",
        "clump", "roughness", "dynamics", "seed"}),
    "particles": frozenset({
        "count", "lifetime", "velocity", "velocity_random", "size",
        "gravity_factor", "damping", "drag", "brownian",
        "frame_start", "frame_end", "seed"}),
    "collision": frozenset({
        "thickness_outer", "thickness_inner", "cloth_friction",
        "damping", "use_particle_kill"}),
    "soft": frozenset({
        "mass", "goal_stiffness", "pull", "push", "bend", "damping",
        "speed", "self_collision", "pin_group"}),
    "wind": frozenset({"strength", "noise", "flow", "seed",
                       "direction", "location"}),
}
ASSET_IMPORT_EXTENSIONS = (
    ".obj", ".fbx", ".gltf", ".glb", ".blend",          # model
    ".png", ".jpg", ".jpeg", ".webp", ".exr", ".tif", ".tiff",  # image
    ".wav", ".mp3", ".ogg", ".flac", ".m4a",            # audio
    ".mp4", ".mov", ".mkv", ".webm",                    # video
    ".ttf", ".otf",                                     # font
)
MAX_CODE_BYTES = 65536

# Keys sync.apply_state may touch.  Everything else is rejected, so a
# sync payload can never smuggle code, paths or operator calls.
SYNC_APPLY_KEYS = frozenset({
    "project_name", "frame_current", "frame_start", "frame_end",
    "fps", "selection", "active_object",
})


class IPCError(Exception):
    """Base error; ``code`` is the stable wire error code."""

    code = "ipc_error"

    def __init__(self, message, code=None):
        super().__init__(message)
        if code:
            self.code = code


class IPCAuthError(IPCError):
    code = "unauthorized"


class IPCValidationError(IPCError):
    code = "invalid_params"


class IPCRemoteError(IPCError):
    """The peer answered with an error object."""

    def __init__(self, message, code="remote_error"):
        super().__init__(message, code=code)


class IPCTimeoutError(IPCError):
    code = "timeout"


# ------------------------------------------------------------------ tokens

def generate_session_token():
    """Fresh per-session token.  Never reuse across server starts."""
    return secrets.token_urlsafe(32)


def _auth_proof(token, nonce):
    return hmac.new(token.encode("utf-8"), nonce.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _check_proof(token, nonce, proof):
    if not isinstance(proof, str) or not proof:
        return False
    return hmac.compare_digest(_auth_proof(token, nonce), proof)


# ------------------------------------------------------------------ framing

def encode_frame(message):
    if not isinstance(message, dict):
        raise IPCValidationError("frame must be a JSON object")
    payload = json.dumps(message, separators=(",", ":"),
                         ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_FRAME_BYTES:
        raise IPCValidationError(
            "frame of %d bytes exceeds %d cap"
            % (len(payload), MAX_FRAME_BYTES))
    return struct.pack(">I", len(payload)) + payload


def _recv_exactly(conn, count):
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = conn.recv(remaining)
        if not chunk:
            raise IPCError("connection closed by peer", code="closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(conn):
    """Read one length-prefixed JSON object; enforce the size cap
    before allocating the payload."""
    header = _recv_exactly(conn, 4)
    (length,) = struct.unpack(">I", header)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise IPCValidationError(
            "frame length %d outside 1..%d" % (length, MAX_FRAME_BYTES))
    payload = _recv_exactly(conn, length)
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise IPCValidationError("frame is not valid UTF-8 JSON: %s" % exc)
    if not isinstance(message, dict):
        raise IPCValidationError("frame must be a JSON object")
    return message


def write_frame(conn, message):
    conn.sendall(encode_frame(message))


# --------------------------------------------------------------- validation

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _require_str(params, key, required=False, max_len=4096):
    value = params.get(key)
    if value is None:
        if required:
            raise IPCValidationError("%s is required" % key)
        return None
    if not isinstance(value, str) or not value.strip():
        raise IPCValidationError("%s must be a non-empty string" % key)
    if len(value) > max_len:
        raise IPCValidationError("%s is too long" % key)
    return value


def _require_int(params, key, required=False, lo=None, hi=None):
    value = params.get(key)
    if value is None:
        if required:
            raise IPCValidationError("%s is required" % key)
        return None
    if not _is_int(value):
        raise IPCValidationError("%s must be an integer" % key)
    if lo is not None and value < lo:
        raise IPCValidationError("%s must be >= %d" % (key, lo))
    if hi is not None and value > hi:
        raise IPCValidationError("%s must be <= %d" % (key, hi))
    return value


def _require_bool(params, key, default=None):
    value = params.get(key, default)
    if value is not None and not isinstance(value, bool):
        raise IPCValidationError("%s must be a boolean" % key)
    return value


def _require_names(params, key):
    value = params.get(key)
    if value is None:
        return None
    if (not isinstance(value, list) or len(value) > MAX_SELECTION
            or any(not isinstance(v, str) or not v or len(v) > 256
                   for v in value)):
        raise IPCValidationError(
            "%s must be a list of at most %d object names"
            % (key, MAX_SELECTION))
    return value


def _require_float(params, key, lo=None, hi=None, default=None):
    value = params.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IPCValidationError("%s must be a number" % key)
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise IPCValidationError("%s must be finite" % key)
    if lo is not None and value < lo:
        raise IPCValidationError("%s must be >= %s" % (key, lo))
    if hi is not None and value > hi:
        raise IPCValidationError("%s must be <= %s" % (key, hi))
    return value


def _require_vec(params, key, size=3, lo=None, hi=None):
    value = params.get(key)
    if value is None:
        return None
    if (not isinstance(value, (list, tuple)) or len(value) != size
            or any(isinstance(v, bool)
                   or not isinstance(v, (int, float)) for v in value)):
        raise IPCValidationError(
            "%s must be %d numbers" % (key, size))
    out = [float(v) for v in value]
    if any(v != v or v in (float("inf"), float("-inf")) for v in out):
        raise IPCValidationError("%s must be finite" % key)
    if lo is not None and any(v < lo for v in out):
        raise IPCValidationError("%s components must be >= %s" % (key, lo))
    if hi is not None and any(v > hi for v in out):
        raise IPCValidationError("%s components must be <= %s" % (key, hi))
    return out


def _require_enum(params, key, allowed, default=None, required=False):
    value = params.get(key)
    if value is None:
        if required:
            raise IPCValidationError("%s is required" % key)
        return default
    if value not in allowed:
        raise IPCValidationError(
            "%s must be one of %s" % (key, ", ".join(allowed)))
    return value


def _require_settings(params, allowed_keys):
    """Flat simulation settings: known keys only, scalar/vec values."""
    value = params.get("settings")
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > 32:
        raise IPCValidationError("settings must be an object")
    unknown = sorted(set(value) - set(allowed_keys))
    if unknown:
        raise IPCValidationError(
            "unknown simulation setting(s): %s" % ", ".join(unknown))
    clean = {}
    for key, item in value.items():
        if isinstance(item, bool) or isinstance(item, str):
            if isinstance(item, str) and len(item) > 256:
                raise IPCValidationError("setting %s is too long" % key)
            clean[key] = item
        elif isinstance(item, (int, float)):
            clean[key] = _require_float({"v": item}, "v")
            if isinstance(item, int):
                clean[key] = item
        elif isinstance(item, (list, tuple)):
            clean[key] = _require_vec({"v": item}, "v")
        else:
            raise IPCValidationError(
                "setting %s must be a number, string, bool or vec3" % key)
    return clean


def _put(clean, params, key, value):
    if value is not None:
        clean[key] = value


def validate_params(command, params):
    """Validate (command, params) against the allowlist schema.

    Returns a cleaned params dict containing only known keys, so a
    handler never sees smuggled extras.  Raises IPCValidationError.
    """
    if command not in COMMANDS:
        raise IPCValidationError("unknown command %r" % (command,),
                                 code="unknown_command")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise IPCValidationError("params must be an object")
    clean = {}
    if command in ("ping", "status", "selection.get", "sync.get_state",
                   "render.status", "render.cancel", "recovery.status",
                   "shot.list", "timeline.get"):
        return clean
    if command == "project.open":
        path = _require_str(params, "path", required=True)
        if not path.lower().endswith((".blend", ".xsx.json")):
            raise IPCValidationError(
                "project.open path must end in .blend or .xsx.json")
        clean["path"] = path
        clean["save_current_first"] = bool(
            _require_bool(params, "save_current_first", False))
    elif command == "project.save":
        path = _require_str(params, "path")
        if path is not None and not path.lower().endswith(".blend"):
            raise IPCValidationError("project.save path must end in .blend")
        if path is not None:
            clean["path"] = path
    elif command == "project.reload":
        clean["save_first"] = bool(_require_bool(params, "save_first", False))
    elif command == "selection.set":
        names = _require_names(params, "names")
        if names is None:
            raise IPCValidationError("names is required")
        clean["names"] = names
        active = _require_str(params, "active", max_len=256)
        if active is not None:
            clean["active"] = active
    elif command == "sync.apply_state":
        state = params.get("state")
        if not isinstance(state, dict) or not state:
            raise IPCValidationError("state must be a non-empty object")
        unknown = sorted(set(state) - SYNC_APPLY_KEYS)
        if unknown:
            raise IPCValidationError(
                "sync state keys not allowed: %s" % ", ".join(unknown))
        inner = {}
        if "project_name" in state:
            inner["project_name"] = _require_str(
                state, "project_name", required=True, max_len=256)
        for key in ("frame_current", "frame_start", "frame_end"):
            if key in state:
                inner[key] = _require_int(state, key, required=True,
                                          lo=0, hi=1000000)
        if "fps" in state:
            fps = state["fps"]
            if (isinstance(fps, bool)
                    or not isinstance(fps, (int, float))
                    or not 1 <= fps <= 240):
                raise IPCValidationError("fps must be a number in 1..240")
            inner["fps"] = float(fps)
        if "selection" in state:
            inner["selection"] = _require_names(state, "selection")
        if "active_object" in state:
            inner["active_object"] = _require_str(
                state, "active_object", required=True, max_len=256)
        if ("frame_start" in inner and "frame_end" in inner
                and inner["frame_end"] < inner["frame_start"]):
            raise IPCValidationError("frame_end is before frame_start")
        clean["state"] = inner
        expected = _require_str(params, "expected_hash", max_len=128)
        if expected is not None:
            clean["expected_hash"] = expected
    elif command == "render.start":
        name = _require_str(params, "job_name", max_len=128) or "preview"
        if any(c in name for c in '/\\:*?"<>|'):
            raise IPCValidationError("job_name contains path characters")
        clean["job_name"] = name
        clean["frame_start"] = _require_int(
            params, "frame_start", lo=0, hi=1000000)
        clean["frame_end"] = _require_int(
            params, "frame_end", lo=0, hi=1000000)
        if (clean["frame_start"] is not None
                and clean["frame_end"] is not None
                and clean["frame_end"] < clean["frame_start"]):
            raise IPCValidationError("frame_end is before frame_start")
        output_dir = _require_str(params, "output_dir")
        if output_dir is not None:
            clean["output_dir"] = output_dir
        for key, hi in (("resolution_x", 7680), ("resolution_y", 7680),
                        ("samples", 4096)):
            value = _require_int(params, key, lo=1, hi=hi)
            if value is not None:
                clean[key] = value
        kind = params.get("kind")
        if kind is not None:
            if kind not in ("PREVIEW", "FINAL"):
                raise IPCValidationError("kind must be PREVIEW or FINAL")
            clean["kind"] = kind
        clean["resume"] = bool(_require_bool(params, "resume", True))
        clean["wait"] = bool(_require_bool(params, "wait", False))
    elif command == "object.list":
        _put(clean, params, "type",
             _require_str(params, "type", max_len=32))
        if clean.get("type"):
            clean["type"] = clean["type"].upper()
        _put(clean, params, "collection",
             _require_str(params, "collection", max_len=256))
        clean["limit"] = _require_int(params, "limit", lo=1, hi=5000) \
            or 1000
        clean["selected_only"] = bool(
            _require_bool(params, "selected_only", False))
    elif command == "object.inspect":
        clean["name"] = _require_str(params, "name", required=True,
                                     max_len=256)
    elif command == "object.add":
        clean["kind"] = _require_enum(params, "kind", OBJECT_KINDS,
                                      default="CUBE")
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["location"] = _require_vec(params, "location") or [0, 0, 0]
        _put(clean, params, "rotation_euler",
             _require_vec(params, "rotation_euler"))
        _put(clean, params, "scale", _require_vec(params, "scale"))
        _put(clean, params, "collection",
             _require_str(params, "collection", max_len=256))
        _put(clean, params, "size",
             _require_float(params, "size", lo=0.001, hi=1000.0))
    elif command == "object.transform":
        clean["name"] = _require_str(params, "name", required=True,
                                     max_len=256)
        for key in ("location", "rotation_euler", "scale"):
            _put(clean, params, key, _require_vec(params, key))
        if not any(k in clean for k in
                   ("location", "rotation_euler", "scale")):
            raise IPCValidationError(
                "object.transform needs location, rotation_euler "
                "and/or scale")
        clean["keyframe"] = bool(_require_bool(params, "keyframe", False))
        _put(clean, params, "frame",
             _require_int(params, "frame", lo=0, hi=1000000))
    elif command == "object.organize":
        names = _require_names(params, "names")
        if not names:
            raise IPCValidationError("names is required")
        clean["names"] = names
        _put(clean, params, "collection",
             _require_str(params, "collection", max_len=256))
        # parent: name to parent under, "" to unparent, absent = keep.
        if "parent" in params:
            parent = params["parent"]
            if parent is not None and (
                    not isinstance(parent, str) or len(parent) > 256):
                raise IPCValidationError("parent must be a name or null")
            clean["parent"] = parent or None
            clean["unparent"] = not parent
        for key in ("hide_viewport", "hide_render", "select"):
            value = _require_bool(params, key)
            if value is not None:
                clean[key] = value
        if len(clean) == 1:
            raise IPCValidationError(
                "object.organize needs collection, parent, hide_* "
                "and/or select")
    elif command == "object.delete":
        names = _require_names(params, "names")
        if not names:
            raise IPCValidationError("names is required")
        if _require_bool(params, "confirm", False) is not True:
            raise IPCValidationError(
                "object.delete requires confirm=true")
        clean["names"] = names
        clean["confirm"] = True
    elif command == "character.create":
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["kind"] = _require_enum(
            params, "kind",
            ("HUMANOID", "QUADRUPED", "BIRD", "MECHANICAL"),
            default="HUMANOID")
        clean["with_rig"] = bool(_require_bool(params, "with_rig", True))
        clean["with_mesh"] = bool(
            _require_bool(params, "with_mesh", True))
        clean["location"] = _require_vec(params, "location") or [0, 0, 0]
    elif command == "rig.create":
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["kind"] = _require_enum(params, "kind", RIG_KINDS,
                                      default="HUMANOID")
        _put(clean, params, "custom_spec",
             _require_str(params, "custom_spec", max_len=16384))
        if clean["kind"] == "CUSTOM" and not clean.get("custom_spec"):
            raise IPCValidationError(
                "CUSTOM rig needs custom_spec "
                "(name,parent,hx,hy,hz,tx,ty,tz;...)")
    elif command == "rig.ik_fk":
        _put(clean, params, "rig",
             _require_str(params, "rig", max_len=256))
        _put(clean, params, "limb", _require_enum(
            params, "limb", ("ARM_L", "ARM_R", "LEG_L", "LEG_R")))
        _put(clean, params, "bone",
             _require_str(params, "bone", max_len=256))
        if not clean.get("limb") and not clean.get("bone"):
            raise IPCValidationError("rig.ik_fk needs limb or bone")
        amount = _require_float(params, "ik_amount", lo=0.0, hi=1.0)
        if amount is None:
            raise IPCValidationError("ik_amount is required (0=FK, 1=IK)")
        clean["ik_amount"] = amount
    elif command == "rig.attach_prop":
        clean["prop"] = _require_str(params, "prop", required=True,
                                     max_len=256)
        _put(clean, params, "rig",
             _require_str(params, "rig", max_len=256))
        clean["side"] = _require_enum(params, "side", ("L", "R"),
                                      default="R")
        _put(clean, params, "bone",
             _require_str(params, "bone", max_len=256))
        clean["detach"] = bool(_require_bool(params, "detach", False))
    elif command in ("shapekey.list", "shapekey.add", "shapekey.set"):
        _put(clean, params, "mesh",
             _require_str(params, "mesh", max_len=256))
        if command != "shapekey.list":
            clean["key"] = _require_str(params, "key", required=True,
                                        max_len=256)
        if command == "shapekey.set":
            value = _require_float(params, "value", lo=-2.0, hi=2.0)
            if value is None:
                raise IPCValidationError("value is required")
            clean["value"] = value
            clean["keyframe"] = bool(
                _require_bool(params, "keyframe", False))
            _put(clean, params, "frame",
                 _require_int(params, "frame", lo=0, hi=1000000))
    elif command == "camera.create":
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["location"] = _require_vec(params, "location") \
            or [0, -4.2, 1.6]
        clean["target"] = _require_vec(params, "target") or [0, 0, 1.0]
        clean["lens"] = _require_float(params, "lens", lo=8.0, hi=300.0) \
            or 50.0
        clean["set_active"] = bool(
            _require_bool(params, "set_active", True))
    elif command == "shot.create":
        clean["name"] = _require_str(params, "name", required=True,
                                     max_len=128)
        clean["frame_start"] = _require_int(
            params, "frame_start", lo=0, hi=1000000) or 1
        clean["frame_end"] = _require_int(
            params, "frame_end", lo=0, hi=1000000) or 24
        if clean["frame_end"] < clean["frame_start"]:
            raise IPCValidationError("frame_end is before frame_start")
        clean["lens"] = _require_float(params, "lens", lo=8.0, hi=300.0) \
            or 50.0
        clean["distance"] = _require_float(
            params, "distance", lo=0.2, hi=1000.0) or 4.2
        clean["height"] = _require_float(params, "height")
        if clean["height"] is None:
            clean["height"] = 1.6
        clean["angle_deg"] = _require_float(params, "angle_deg") or 0.0
        clean["target_z"] = _require_float(params, "target_z")
        if clean["target_z"] is None:
            clean["target_z"] = 1.0
    elif command == "shot.activate":
        clean["name"] = _require_str(params, "name", required=True,
                                     max_len=128)
    elif command == "material.apply":
        names = _require_names(params, "names")
        if names:
            clean["names"] = names
        clean["preset"] = _require_enum(params, "preset",
                                        MATERIAL_PRESETS,
                                        default="REALISTIC_PBR")
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        color = params.get("base_color")
        if color is not None:
            if isinstance(color, (list, tuple)) and len(color) == 3:
                color = list(color) + [1.0]
            clean["base_color"] = _require_vec(
                {"base_color": color}, "base_color", size=4,
                lo=0.0, hi=1.0)
    elif command == "lighting.apply":
        clean["preset"] = _require_enum(params, "preset",
                                        LIGHTING_PRESETS,
                                        default="THREE_POINT")
        clean["replace"] = bool(_require_bool(params, "replace", True))
    elif command == "light.add":
        clean["kind"] = _require_enum(params, "kind", LIGHT_KINDS,
                                      default="AREA")
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["location"] = _require_vec(params, "location") \
            or [2.5, -3.0, 3.0]
        clean["target"] = _require_vec(params, "target") or [0, 0, 1.0]
        clean["energy"] = _require_float(params, "energy", lo=0.0,
                                         hi=1000000.0)
        if clean["energy"] is None:
            clean["energy"] = 600.0
        _put(clean, params, "color",
             _require_vec(params, "color", lo=0.0, hi=1.0))
        clean["size"] = _require_float(params, "size", lo=0.01,
                                       hi=100.0) or 2.0
    elif command == "timeline.set":
        for key in ("frame_current", "frame_start", "frame_end"):
            _put(clean, params, key,
                 _require_int(params, key, lo=0, hi=1000000))
        fps = _require_float(params, "fps", lo=1.0, hi=240.0)
        _put(clean, params, "fps", fps)
        if ("frame_start" in clean and "frame_end" in clean
                and clean["frame_end"] < clean["frame_start"]):
            raise IPCValidationError("frame_end is before frame_start")
        if not clean:
            raise IPCValidationError(
                "timeline.set needs frame_current/start/end and/or fps")
    elif command == "code.execute":
        if _require_bool(params, "confirm", False) is not True:
            raise IPCValidationError(
                "code.execute runs Python in Blender and requires "
                "confirm=true")
        source = params.get("source")
        if not isinstance(source, str) or not source.strip():
            raise IPCValidationError("source must be non-empty Python")
        if len(source.encode("utf-8")) > MAX_CODE_BYTES:
            raise IPCValidationError(
                "source exceeds %d bytes" % MAX_CODE_BYTES)
        clean["source"] = source
        clean["confirm"] = True
        _put(clean, params, "name",
             _require_str(params, "name", max_len=128))
    elif command == "simulation.apply":
        clean["kind"] = _require_enum(params, "kind", SIM_KINDS,
                                      required=True)
        if clean["kind"] != "wind":
            clean["object"] = _require_str(params, "object",
                                           required=True, max_len=256)
        else:
            _put(clean, params, "object",
                 _require_str(params, "object", max_len=256))
            _put(clean, params, "name",
                 _require_str(params, "name", max_len=256))
        clean["settings"] = _require_settings(
            params, SIM_SETTING_KEYS[clean["kind"]])
        for key, allowed in (
                ("body_type", ("ACTIVE", "PASSIVE")),
                ("collision_shape", ("BOX", "SPHERE", "CAPSULE",
                                     "CYLINDER", "CONE", "CONVEX_HULL",
                                     "MESH"))):
            if key in clean["settings"] \
                    and clean["settings"][key] not in allowed:
                raise IPCValidationError(
                    "%s must be one of %s" % (key, ", ".join(allowed)))
    elif command == "simulation.bake":
        clean["action"] = _require_enum(
            params, "action",
            ("status", "bake", "invalidate", "rebake"),
            default="status")
        _put(clean, params, "object",
             _require_str(params, "object", max_len=256))
    elif command == "asset.import":
        path = _require_str(params, "path", required=True)
        if not path.lower().endswith(ASSET_IMPORT_EXTENSIONS):
            raise IPCValidationError(
                "asset.import supports model/image/audio/video/font "
                "files, not %r" % path.rsplit(".", 1)[-1])
        clean["path"] = path
        _put(clean, params, "name",
             _require_str(params, "name", max_len=256))
        clean["location"] = _require_vec(params, "location") or [0, 0, 0]
        _put(clean, params, "collection",
             _require_str(params, "collection", max_len=256))
        _put(clean, params, "category",
             _require_str(params, "category", max_len=128))
        clean["frame_start"] = _require_int(
            params, "frame_start", lo=0, hi=1000000) or 1
        clean["channel"] = _require_int(params, "channel", lo=1,
                                        hi=128) or 1
        _put(clean, params, "text",
             _require_str(params, "text", max_len=4096))
    elif command == "recovery.restore":
        path = _require_str(params, "path")
        if path is not None:
            if not path.lower().endswith(".blend"):
                raise IPCValidationError(
                    "recovery.restore path must end in .blend")
            clean["path"] = path
        clean["force"] = bool(_require_bool(params, "force", False))
    return clean


def state_hash(state):
    """Stable hash of a sync state, for optimistic-concurrency checks."""
    payload = json.dumps(state, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


# -------------------------------------------------------------- session file

def default_session_path():
    """Per-user session file location (contains the token: keep it in
    a private temp dir, never in the project)."""
    override = os.environ.get("XSX_BLENDER_SESSION")
    if override:
        return override
    return os.path.join(tempfile.gettempdir(), "xsx-studio",
                        "blender-session.json")


def write_session_file(path, host, port, token, pid=None):
    """Atomically write {host, port, token, pid, protocol} with
    owner-only permissions where the OS supports them."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    record = {
        "format": "xsx-blender-session",
        "protocol": PROTOCOL_VERSION,
        "host": host,
        "port": int(port),
        "token": token,
        "pid": int(pid if pid is not None else os.getpid()),
        "created_at": time.time(),
    }
    tmp = "%s.tmp-%d" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows: ACLs are inherited from the per-user temp dir
    return record


def read_session_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        record = json.load(handle)
    if not isinstance(record, dict) \
            or record.get("format") != "xsx-blender-session":
        raise IPCValidationError("not an XSX Blender session file: %s" % path)
    if record.get("protocol") != PROTOCOL_VERSION:
        raise IPCValidationError(
            "session protocol %r != %d"
            % (record.get("protocol"), PROTOCOL_VERSION))
    host, port, token = record.get("host"), record.get("port"), \
        record.get("token")
    if host not in _LOOPBACK_HOSTS or not _is_int(port) \
            or not 0 < port < 65536 \
            or not isinstance(token, str) or len(token) < 16:
        raise IPCValidationError("session file is incomplete or unsafe")
    return record


def remove_session_file(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# ------------------------------------------------------------------- server

class BlenderIPCServer:
    """Threaded loopback RPC server.

    ``handler(command, params) -> dict`` runs on a connection thread;
    the Blender add-on supplies a handler that marshals work onto
    Blender's main thread.  A handler may raise IPCError for a coded
    error reply; any other exception becomes ``handler_error`` with
    its message (never a traceback on the wire).
    """

    def __init__(self, handler, token=None, host="127.0.0.1", port=0,
                 session_path=None, auth_timeout=AUTH_TIMEOUT):
        if host not in _LOOPBACK_HOSTS:
            raise IPCValidationError(
                "refusing non-loopback bind host %r" % (host,))
        if not callable(handler):
            raise IPCValidationError("handler must be callable")
        self._handler = handler
        self.host = "127.0.0.1" if host == "localhost" else host
        self._requested_port = int(port)
        self.token = token or generate_session_token()
        if len(self.token) < 16:
            raise IPCValidationError("session token is too short")
        self.session_path = session_path
        self.auth_timeout = float(auth_timeout)
        self.session_id = uuid.uuid4().hex
        self.port = None
        self.started_at = None
        self.auth_failures = 0
        self.commands_served = 0
        self.last_command = None
        self.last_error = None
        self._socket = None
        self._thread = None
        self._stopping = threading.Event()
        self._clients = set()
        self._lock = threading.Lock()

    @property
    def running(self):
        return self._socket is not None and not self._stopping.is_set()

    @property
    def address(self):
        return (self.host, self.port)

    def start(self):
        if self.running:
            return self
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self._requested_port))
        sock.listen(8)
        sock.settimeout(0.25)
        self._socket = sock
        self.port = sock.getsockname()[1]
        self.started_at = time.time()
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._accept_loop, name="xsx-blender-ipc",
            daemon=True)
        self._thread.start()
        if self.session_path:
            write_session_file(self.session_path, self.host, self.port,
                               self.token)
        return self

    def stop(self):
        self._stopping.set()
        sock, self._socket = self._socket, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for conn in clients:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self.session_path:
            remove_session_file(self.session_path)
        self.port = None

    def status(self):
        return {
            "running": self.running,
            "host": self.host,
            "port": self.port,
            "session_id": self.session_id,
            "protocol": PROTOCOL_VERSION,
            "started_at": self.started_at,
            "auth_failures": self.auth_failures,
            "commands_served": self.commands_served,
            "last_command": self.last_command,
            "last_error": self.last_error,
            "session_path": self.session_path,
            "commands": sorted(COMMANDS),
        }

    def _accept_loop(self):
        while not self._stopping.is_set():
            try:
                conn, _addr = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self._lock:
                self._clients.add(conn)
            threading.Thread(target=self._serve_client, args=(conn,),
                             name="xsx-blender-ipc-client",
                             daemon=True).start()

    def _serve_client(self, conn):
        try:
            conn.settimeout(self.auth_timeout)
            nonce = secrets.token_urlsafe(24)
            write_frame(conn, {
                "type": "challenge", "protocol": PROTOCOL_VERSION,
                "nonce": nonce, "server": "xsx-blender",
                "session_id": self.session_id})
            auth = read_frame(conn)
            if auth.get("type") != "auth" \
                    or auth.get("protocol") != PROTOCOL_VERSION \
                    or not _check_proof(self.token, nonce,
                                        auth.get("proof")):
                with self._lock:
                    self.auth_failures += 1
                    self.last_error = "unauthorized connection refused"
                try:
                    write_frame(conn, {
                        "type": "error",
                        "error": {"code": "unauthorized",
                                  "message": "authentication failed"}})
                except OSError:
                    pass
                return
            write_frame(conn, {
                "type": "auth_ok", "protocol": PROTOCOL_VERSION,
                "session_id": self.session_id,
                "commands": sorted(COMMANDS)})
            conn.settimeout(None)
            while not self._stopping.is_set():
                request = read_frame(conn)
                write_frame(conn, self._dispatch(request))
        except (IPCError, OSError, ValueError):
            pass  # peer went away / spoke garbage: drop the connection
        finally:
            with self._lock:
                self._clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch(self, request):
        request_id = request.get("id")
        command = request.get("command")
        try:
            if request.get("type") != "request":
                raise IPCValidationError("expected a request frame")
            params = validate_params(command, request.get("params"))
            result = self._handler(command, params)
            if result is None:
                result = {}
            if not isinstance(result, dict):
                raise IPCError("handler returned a non-object result",
                               code="handler_error")
            with self._lock:
                self.commands_served += 1
                self.last_command = command
            return {"type": "response", "id": request_id, "ok": True,
                    "result": result}
        except IPCError as exc:
            with self._lock:
                self.last_error = "%s: %s" % (command, exc)
            return {"type": "response", "id": request_id, "ok": False,
                    "error": {"code": exc.code, "message": str(exc)}}
        except Exception as exc:  # handler bug: coded reply, stay alive
            with self._lock:
                self.last_error = "%s: %s" % (command, exc)
            return {"type": "response", "id": request_id, "ok": False,
                    "error": {"code": "handler_error",
                              "message": "%s: %s"
                                         % (type(exc).__name__, exc)}}


# ------------------------------------------------------------------- client

class BlenderIPCClient:
    """Desktop-side client.  One connection, sequential calls.

    ``from_session_file`` + ``recover`` cover the Blender-restart
    case: after a crash/restart the session file holds a new port and
    token, and ``recover`` re-reads it and reconnects.
    """

    def __init__(self, host, port, token, timeout=DEFAULT_CALL_TIMEOUT):
        if host not in _LOOPBACK_HOSTS:
            raise IPCValidationError(
                "refusing non-loopback host %r" % (host,))
        if not isinstance(token, str) or len(token) < 16:
            raise IPCValidationError("session token is too short")
        self.host = "127.0.0.1" if host == "localhost" else host
        self.port = int(port)
        self._token = token
        self.timeout = float(timeout)
        self.session_id = None
        self.commands = []
        self.session_path = None
        self._socket = None
        self._counter = 0
        self._lock = threading.Lock()

    @classmethod
    def from_session_file(cls, path=None, timeout=DEFAULT_CALL_TIMEOUT):
        path = path or default_session_path()
        record = read_session_file(path)
        client = cls(record["host"], record["port"], record["token"],
                     timeout=timeout)
        client.session_path = path
        return client

    @property
    def connected(self):
        return self._socket is not None

    def connect(self, timeout=None):
        if self._socket is not None:
            return self
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout if timeout is not None else self.timeout)
        try:
            sock.connect((self.host, self.port))
            challenge = read_frame(sock)
            if challenge.get("type") != "challenge" \
                    or challenge.get("protocol") != PROTOCOL_VERSION \
                    or not isinstance(challenge.get("nonce"), str):
                raise IPCAuthError("unexpected handshake from peer")
            write_frame(sock, {
                "type": "auth", "protocol": PROTOCOL_VERSION,
                "proof": _auth_proof(self._token, challenge["nonce"])})
            reply = read_frame(sock)
            if reply.get("type") != "auth_ok":
                error = reply.get("error") or {}
                raise IPCAuthError(error.get("message")
                                   or "authentication failed")
        except socket.timeout as exc:
            sock.close()
            raise IPCTimeoutError("connect/auth timed out: %s" % exc)
        except BaseException:
            sock.close()
            raise
        self._socket = sock
        self.session_id = reply.get("session_id")
        self.commands = list(reply.get("commands") or [])
        return self

    def close(self):
        sock, self._socket = self._socket, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()
        return False

    def recover(self, session_path=None):
        """Reconnect after Blender restarted: re-read the session file
        (new port/token) and connect.  Returns the new session id."""
        path = session_path or self.session_path or default_session_path()
        record = read_session_file(path)
        self.close()
        self.host = "127.0.0.1" if record["host"] == "localhost" \
            else record["host"]
        self.port = int(record["port"])
        self._token = record["token"]
        self.session_path = path
        self.connect()
        return self.session_id

    def call(self, command, params=None, timeout=None):
        # Validate locally too: fail fast, never send junk.
        clean = validate_params(command, params)
        with self._lock:
            if self._socket is None:
                self.connect()
            self._counter += 1
            request_id = self._counter
            self._socket.settimeout(
                timeout if timeout is not None else self.timeout)
            try:
                write_frame(self._socket, {
                    "type": "request", "id": request_id,
                    "command": command, "params": clean})
                reply = read_frame(self._socket)
            except socket.timeout as exc:
                self.close()
                raise IPCTimeoutError(
                    "%s timed out: %s" % (command, exc))
            except (IPCError, OSError):
                self.close()
                raise
            if reply.get("type") != "response" \
                    or reply.get("id") != request_id:
                self.close()
                raise IPCError("mismatched response to %s" % command,
                               code="protocol_error")
            if not reply.get("ok"):
                error = reply.get("error") or {}
                raise IPCRemoteError(error.get("message") or "remote error",
                                     code=error.get("code")
                                     or "remote_error")
            return reply.get("result") or {}

    # Convenience wrappers, one per allowlisted command.
    def ping(self):
        return self.call("ping")

    def status(self):
        return self.call("status")

    def open_project(self, path, save_current_first=False):
        return self.call("project.open", {
            "path": path, "save_current_first": save_current_first})

    def save_project(self, path=None):
        return self.call("project.save",
                         {"path": path} if path else {})

    def reload_project(self, save_first=False):
        return self.call("project.reload", {"save_first": save_first})

    def get_selection(self):
        return self.call("selection.get")

    def set_selection(self, names, active=None):
        params = {"names": list(names)}
        if active:
            params["active"] = active
        return self.call("selection.set", params)

    def get_sync_state(self):
        return self.call("sync.get_state")

    def apply_sync_state(self, state, expected_hash=None):
        params = {"state": dict(state)}
        if expected_hash:
            params["expected_hash"] = expected_hash
        return self.call("sync.apply_state", params)

    def render_start(self, job_name="preview", frame_start=None,
                     frame_end=None, output_dir=None, resolution_x=None,
                     resolution_y=None, samples=None, kind=None,
                     resume=True, wait=False, timeout=None):
        params = {"job_name": job_name, "resume": resume, "wait": wait}
        for key, value in (("frame_start", frame_start),
                           ("frame_end", frame_end),
                           ("output_dir", output_dir),
                           ("resolution_x", resolution_x),
                           ("resolution_y", resolution_y),
                           ("samples", samples), ("kind", kind)):
            if value is not None:
                params[key] = value
        return self.call("render.start", params, timeout=timeout)

    def render_status(self):
        return self.call("render.status")

    def render_cancel(self):
        return self.call("render.cancel")

    def recovery_status(self):
        return self.call("recovery.status")

    def recovery_restore(self, path=None, force=False):
        params = {"force": force}
        if path:
            params["path"] = path
        return self.call("recovery.restore", params)

    # -- scene / rig / camera / look / timeline / code / sim / assets
    def list_objects(self, type=None, collection=None, limit=1000,
                     selected_only=False):
        params = {"limit": limit, "selected_only": selected_only}
        if type:
            params["type"] = type
        if collection:
            params["collection"] = collection
        return self.call("object.list", params)

    def inspect_object(self, name):
        return self.call("object.inspect", {"name": name})

    def add_object(self, kind="CUBE", name=None, location=(0, 0, 0),
                   rotation_euler=None, scale=None, collection=None,
                   size=None):
        params = {"kind": kind, "location": list(location)}
        for key, value in (("name", name),
                           ("rotation_euler", rotation_euler),
                           ("scale", scale), ("collection", collection),
                           ("size", size)):
            if value is not None:
                params[key] = list(value) if isinstance(
                    value, (list, tuple)) else value
        return self.call("object.add", params)

    def transform_object(self, name, location=None, rotation_euler=None,
                         scale=None, keyframe=False, frame=None):
        params = {"name": name, "keyframe": keyframe}
        for key, value in (("location", location),
                           ("rotation_euler", rotation_euler),
                           ("scale", scale), ("frame", frame)):
            if value is not None:
                params[key] = list(value) if isinstance(
                    value, (list, tuple)) else value
        return self.call("object.transform", params)

    def organize_objects(self, names, collection=None, parent=...,
                         hide_viewport=None, hide_render=None,
                         select=None):
        params = {"names": list(names)}
        if collection:
            params["collection"] = collection
        if parent is not ...:
            params["parent"] = parent  # None/"" unparents
        for key, value in (("hide_viewport", hide_viewport),
                           ("hide_render", hide_render),
                           ("select", select)):
            if value is not None:
                params[key] = value
        return self.call("object.organize", params)

    def delete_objects(self, names, confirm=False):
        return self.call("object.delete",
                         {"names": list(names), "confirm": confirm})

    def create_character(self, name=None, kind="HUMANOID",
                         with_rig=True, with_mesh=True,
                         location=(0, 0, 0)):
        params = {"kind": kind, "with_rig": with_rig,
                  "with_mesh": with_mesh, "location": list(location)}
        if name:
            params["name"] = name
        return self.call("character.create", params)

    def create_rig(self, name=None, kind="HUMANOID", custom_spec=None):
        params = {"kind": kind}
        if name:
            params["name"] = name
        if custom_spec:
            params["custom_spec"] = custom_spec
        return self.call("rig.create", params)

    def set_ik_fk(self, ik_amount, limb=None, bone=None, rig=None):
        params = {"ik_amount": ik_amount}
        for key, value in (("limb", limb), ("bone", bone), ("rig", rig)):
            if value:
                params[key] = value
        return self.call("rig.ik_fk", params)

    def attach_prop(self, prop, side="R", bone=None, rig=None,
                    detach=False):
        params = {"prop": prop, "side": side, "detach": detach}
        if bone:
            params["bone"] = bone
        if rig:
            params["rig"] = rig
        return self.call("rig.attach_prop", params)

    def list_shape_keys(self, mesh=None):
        return self.call("shapekey.list",
                         {"mesh": mesh} if mesh else {})

    def add_shape_key(self, key, mesh=None):
        params = {"key": key}
        if mesh:
            params["mesh"] = mesh
        return self.call("shapekey.add", params)

    def set_shape_key(self, key, value, mesh=None, keyframe=False,
                      frame=None):
        params = {"key": key, "value": value, "keyframe": keyframe}
        if mesh:
            params["mesh"] = mesh
        if frame is not None:
            params["frame"] = frame
        return self.call("shapekey.set", params)

    def create_camera(self, name=None, location=(0, -4.2, 1.6),
                      target=(0, 0, 1.0), lens=50.0, set_active=True):
        params = {"location": list(location), "target": list(target),
                  "lens": lens, "set_active": set_active}
        if name:
            params["name"] = name
        return self.call("camera.create", params)

    def list_shots(self):
        return self.call("shot.list")

    def create_shot(self, name, frame_start=1, frame_end=24, lens=50.0,
                    distance=4.2, height=1.6, angle_deg=0.0,
                    target_z=1.0):
        return self.call("shot.create", {
            "name": name, "frame_start": frame_start,
            "frame_end": frame_end, "lens": lens, "distance": distance,
            "height": height, "angle_deg": angle_deg,
            "target_z": target_z})

    def activate_shot(self, name):
        return self.call("shot.activate", {"name": name})

    def apply_material(self, preset="REALISTIC_PBR", names=None,
                       name=None, base_color=None):
        params = {"preset": preset}
        if names:
            params["names"] = list(names)
        if name:
            params["name"] = name
        if base_color is not None:
            params["base_color"] = list(base_color)
        return self.call("material.apply", params)

    def apply_lighting(self, preset="THREE_POINT", replace=True):
        return self.call("lighting.apply",
                         {"preset": preset, "replace": replace})

    def add_light(self, kind="AREA", name=None, location=(2.5, -3, 3),
                  target=(0, 0, 1), energy=600.0, color=None, size=2.0):
        params = {"kind": kind, "location": list(location),
                  "target": list(target), "energy": energy, "size": size}
        if name:
            params["name"] = name
        if color is not None:
            params["color"] = list(color)
        return self.call("light.add", params)

    def get_timeline(self):
        return self.call("timeline.get")

    def set_timeline(self, frame_current=None, frame_start=None,
                     frame_end=None, fps=None):
        params = {}
        for key, value in (("frame_current", frame_current),
                           ("frame_start", frame_start),
                           ("frame_end", frame_end), ("fps", fps)):
            if value is not None:
                params[key] = value
        return self.call("timeline.set", params)

    def execute_code(self, source, name=None, confirm=False,
                     timeout=None):
        """Run Python on the live Blender scene (authenticated only;
        confirm=True is required so a stray call cannot do it)."""
        params = {"source": source, "confirm": confirm}
        if name:
            params["name"] = name
        return self.call("code.execute", params, timeout=timeout)

    def apply_simulation(self, kind, object=None, settings=None,
                         name=None):
        params = {"kind": kind, "settings": dict(settings or {})}
        if object:
            params["object"] = object
        if name:
            params["name"] = name
        return self.call("simulation.apply", params)

    def simulation_bake(self, action="status", object=None,
                        timeout=None):
        params = {"action": action}
        if object:
            params["object"] = object
        return self.call("simulation.bake", params, timeout=timeout)

    def import_asset(self, path, name=None, location=(0, 0, 0),
                     collection=None, category=None, frame_start=1,
                     channel=1, text=None):
        params = {"path": path, "location": list(location),
                  "frame_start": frame_start, "channel": channel}
        for key, value in (("name", name), ("collection", collection),
                           ("category", category), ("text", text)):
            if value:
                params[key] = value
        return self.call("asset.import", params)


def build_blender_launch_command(blender_executable, addon_parent,
                                 session_path=None, project_path=None,
                                 background=False):
    """Argv + env for the desktop to launch Blender with the XSX
    add-on registered and the IPC server started.

    ``addon_parent`` is the directory containing the ``xsx_studio``
    package (``studio_addon/`` in the repo).  The server mints its
    token inside Blender and publishes it only via the session file;
    the desktop then connects with
    ``BlenderIPCClient.from_session_file(session_path)``.  No token
    ever appears in argv (visible in process listings) or the env.
    """
    if not blender_executable or not addon_parent:
        raise IPCValidationError(
            "blender_executable and addon_parent are required")
    session_path = session_path or default_session_path()
    expr = ("import sys; sys.path.insert(0, %r); "
            "import xsx_studio; xsx_studio.register(); "
            "from xsx_studio import desktop_ipc; "
            "desktop_ipc.start_server(session_path=%r)"
            % (os.path.abspath(addon_parent),
               os.path.abspath(session_path)))
    if background:
        # No GUI event loop to pump the command queue: the main
        # thread must serve.  (bpy from socket threads crashes.)
        expr += "; desktop_ipc.serve_forever()"
    argv = [blender_executable]
    if background:
        argv.append("-b")
    if project_path:
        argv.append(project_path)
    argv += ["--python-expr", expr]
    env = {"XSX_BLENDER_SESSION": os.path.abspath(session_path)}
    return {"argv": argv, "env": env, "session_path": session_path}


__all__ = [
    "PROTOCOL_VERSION", "MAX_FRAME_BYTES", "COMMANDS", "SYNC_APPLY_KEYS",
    "OBJECT_KINDS", "RIG_KINDS", "MATERIAL_PRESETS", "LIGHTING_PRESETS",
    "LIGHT_KINDS", "SIM_KINDS", "SIM_SETTING_KEYS",
    "ASSET_IMPORT_EXTENSIONS", "MAX_CODE_BYTES",
    "IPCError", "IPCAuthError", "IPCValidationError", "IPCRemoteError",
    "IPCTimeoutError", "generate_session_token", "encode_frame",
    "read_frame", "write_frame", "validate_params", "state_hash",
    "default_session_path", "write_session_file", "read_session_file",
    "remove_session_file", "BlenderIPCServer", "BlenderIPCClient",
    "build_blender_launch_command",
]
