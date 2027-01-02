"""Desktop comms: authenticated IPC server inside Blender.

The socket/thread/auth layer is ``ipc_protocol`` (vendored, identical
to ``xsx/blender_ipc.py`` on the desktop side).  This module is the
Blender side of the allowlisted commands:

    ping, status, project.open/save/reload, selection.get/set,
    sync.get_state/apply_state, render.start/status/cancel,
    recovery.status/restore, object.list/inspect/add/transform/
    organize/delete, character.create, rig.create/ik_fk/attach_prop,
    shapekey.list/add/set, camera.create, shot.list/create/activate,
    material.apply, lighting.apply, light.add, timeline.get/set,
    code.execute (authenticated + confirm), simulation.apply/bake,
    asset.import (model/image/audio/video/font)

Threading: bpy is main-thread only -- calling it from a socket
thread crashes Blender (verified: open_mainfile from a connection
thread segfaults 5.2 headless).  So socket threads only enqueue
commands; execution always happens on the main thread.  In a GUI
session a persistent ``bpy.app.timers`` callback pumps the queue and
steps the render one frame per tick, so the UI stays alive between
frames and ``render.cancel`` lands between frames.  In background
mode (``blender -b``) there is no event loop, so the launching
script must call ``serve_forever()`` (the desktop launch command
does) or drive ``pump()`` itself.  ``render.start`` therefore never
blocks: it returns ``state=running`` and the desktop polls
``render.status`` (``wait=true`` is accepted and reported back as
poll-instead, never as a main-thread block).

The session token lives only in server memory and the owner-only
session file -- never in scene/window properties, so it cannot be
saved into a .blend.  The server does not autostart unless the user
presses Start in the Desktop Link panel or the desktop launches
Blender with ``XSX_BLENDER_IPC_AUTOSTART=1`` in the environment.
Unregistering the add-on always stops the server: no orphan socket.
"""
import os
import queue
import threading
import time

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator

from . import (camera_ops, code_runner, ipc_protocol as ipc,
               materials_lighting, mesh_authoring, rigging,
               simulation_ops)
from .operators import project_manifest, write_manifest
from .render_queue import apply_job_settings, frame_path

ADDON_VERSION = (0, 1, 0)
_COMMAND_TIMEOUT = 180.0     # socket thread waiting for main thread
_TIMER_INTERVAL = 0.05

_server = None
_queue = queue.Queue()
_exec_lock = threading.RLock()
_timer_running = False
_last_sync_hash = ""


# ------------------------------------------------------------------ render

class _RenderController:
    """One render job at a time, stepped frame by frame.

    State machine: idle -> running -> done | cancelled | error.
    Cancel is a flag checked between frames; already-rendered frames
    stay on disk and a later start with resume=true skips them, which
    is the recovery path after a cancel or a crash.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.state = "idle"
        self.job_name = ""
        self.frame_start = self.frame_end = self.current_frame = 0
        self.rendered = self.skipped = 0
        self.output_dir = ""
        self.error = ""
        self.started_at = None
        self.finished_at = None
        self._cancel = threading.Event()
        self._next_frame = None
        self._resume = True

    @property
    def running(self):
        return self.state in ("running", "cancelling")

    def status(self):
        with self._lock:
            total = max(0, self.frame_end - self.frame_start + 1) \
                if self.job_name else 0
            done = self.rendered + self.skipped
            elapsed = (time.time() - self.started_at) \
                if self.started_at else None
            eta = None
            if self.state == "running" and done and total > done \
                    and elapsed:
                eta = elapsed / done * (total - done)
            return {
                "state": self.state,
                "percent": round(100.0 * done / total, 1) if total else 0.0,
                "elapsed_seconds": elapsed,
                "eta_seconds": eta,
                "job_name": self.job_name,
                "frame_start": self.frame_start,
                "frame_end": self.frame_end,
                "current_frame": self.current_frame,
                "rendered": self.rendered,
                "skipped": self.skipped,
                "total_frames": total,
                "progress": (done / total) if total else 0.0,
                "output_dir": self.output_dir,
                "error": self.error,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
            }

    def start(self, scene, params):
        with self._lock:
            if self.running:
                raise ipc.IPCError(
                    "render %r is already %s" % (self.job_name, self.state),
                    code="render_busy")
        props = scene.xsx
        name = params.get("job_name") or "preview"
        job = next((j for j in props.jobs if j.name == name), None)
        if job is None:
            job = props.jobs.add()
            job.name = name
        job.kind = params.get("kind") or job.kind or 'PREVIEW'
        job.frame_start = params.get("frame_start") \
            if params.get("frame_start") is not None else scene.frame_start
        job.frame_end = params.get("frame_end") \
            if params.get("frame_end") is not None else scene.frame_end
        if job.frame_end < job.frame_start:
            raise ipc.IPCValidationError("frame_end is before frame_start")
        for key in ("resolution_x", "resolution_y", "samples"):
            if params.get(key) is not None:
                setattr(job, key, params[key])
        output_dir = params.get("output_dir") or job.output_dir
        if not output_dir and props.project_root:
            output_dir = os.path.join(
                bpy.path.abspath(props.project_root), "renders", name)
        if not output_dir:
            raise ipc.IPCValidationError(
                "render.start needs output_dir (or a project root)")
        job.output_dir = bpy.path.abspath(output_dir)
        os.makedirs(job.output_dir, exist_ok=True)
        props.job_index = list(props.jobs).index(job)
        apply_job_settings(scene, job)
        job.status = "running"
        job.rendered = job.skipped = 0
        with self._lock:
            self.state = "running"
            self.job_name = name
            self.frame_start, self.frame_end = job.frame_start, job.frame_end
            self.current_frame = job.frame_start
            self.rendered = self.skipped = 0
            self.output_dir = job.output_dir
            self.error = ""
            self.started_at = time.time()
            self.finished_at = None
            self._cancel.clear()
            self._next_frame = job.frame_start
            self._resume = bool(params.get("resume", True))
        _ensure_timer()
        return self.status()

    def cancel(self):
        with self._lock:
            if self.state == "running":
                self.state = "cancelling"
                self._cancel.set()
        return self.status()

    def _finish(self, scene, state, error=""):
        with self._lock:
            self.state = state
            self.error = error
            self.finished_at = time.time()
            rendered, skipped, name = self.rendered, self.skipped, \
                self.job_name
        job = next((j for j in scene.xsx.jobs if j.name == name), None)
        if job is not None:
            job.rendered, job.skipped = rendered, skipped
            job.status = ("%s rendered=%d skipped=%d"
                          % (state, rendered, skipped)) if not error \
                else "error: %s" % error
        scene.xsx.last_render_summary = "%s: %s" % (
            name, job.status if job is not None else state)

    def step(self):
        """Render (or skip) exactly one frame.  Main thread / lock held
        by caller.  Returns True while more frames remain."""
        if not self.running:
            return False
        scene = bpy.context.scene
        if self._cancel.is_set():
            self._finish(scene, "cancelled")
            return False
        job = next((j for j in scene.xsx.jobs
                    if j.name == self.job_name), None)
        if job is None:
            self._finish(scene, "error", "render job vanished")
            return False
        frame = self._next_frame
        if frame is None or frame > self.frame_end:
            self._finish(scene, "done")
            return False
        self.current_frame = frame
        path = frame_path(job, frame)
        try:
            if self._resume and os.path.exists(path) \
                    and os.path.getsize(path) > 0:
                with self._lock:
                    self.skipped += 1
            else:
                scene.frame_set(frame)
                scene.render.filepath = path
                bpy.ops.render.render(write_still=True)
                with self._lock:
                    self.rendered += 1
        except Exception as exc:
            self._finish(scene, "error", "%s: %s"
                         % (type(exc).__name__, exc))
            return False
        self._next_frame = frame + 1
        if self._next_frame > self.frame_end:
            self._finish(scene, "done")
            return False
        return True

    def run_to_completion(self):
        """Blocking loop for direct main-thread scripts only.  The
        IPC path never uses it: pump() steps frames so queued
        render.cancel commands execute between frames."""
        while self.running:
            with _exec_lock:
                more = self.step()
            if not more:
                break
        return self.status()


_render = _RenderController()


# ------------------------------------------------------------- scene helpers

def _scene():
    return bpy.context.scene


def _selected_names(scene):
    return [o.name for o in scene.objects if o.select_get()]


def _active_name():
    active = bpy.context.view_layer.objects.active
    return active.name if active is not None else None


def _selection_state(scene):
    return {"names": _selected_names(scene), "active": _active_name()}


def _set_selection(scene, names, active=None):
    wanted = list(names)
    missing = [n for n in wanted if bpy.data.objects.get(n) is None]
    for obj in scene.objects:
        obj.select_set(obj.name in wanted)
    active_obj = bpy.data.objects.get(active) if active else None
    if active_obj is None and wanted:
        active_obj = bpy.data.objects.get(wanted[0])
    if active_obj is not None:
        active_obj.select_set(True)
        bpy.context.view_layer.objects.active = active_obj
    result = _selection_state(scene)
    result["missing"] = missing
    return result


def _sync_state(scene):
    props = scene.xsx
    state = {
        "project_name": props.project_name,
        "project_type": props.project_type,
        "art_direction": props.art_direction,
        "animation_method": props.animation_method,
        "project_root": props.project_root,
        "workspace_name": props.workspace_name,
        "filepath": bpy.data.filepath or "",
        "dirty": bool(bpy.data.is_dirty),
        "scene_name": scene.name,
        "frame_current": scene.frame_current,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps / scene.render.fps_base,
        "selection": _selected_names(scene),
        "active_object": _active_name(),
        "objects": [o.name for o in scene.objects],
        "assets": [{"name": a.name, "kind": a.kind,
                    "object_name": a.object_name, "category": a.category}
                   for a in props.assets],
        "shots": [{"name": s.name, "camera_name": s.camera_name,
                   "frame_start": s.frame_start, "frame_end": s.frame_end}
                  for s in props.shots],
        "render_jobs": [{"name": j.name, "kind": j.kind,
                         "frame_start": j.frame_start,
                         "frame_end": j.frame_end, "status": j.status}
                        for j in props.jobs],
        "camera": scene.camera.name if scene.camera else None,
        "manifest": project_manifest(scene),
    }
    state["hash"] = ipc.state_hash(
        {k: v for k, v in state.items() if k != "dirty"})
    return state


def _status():
    scene = _scene()
    props = scene.xsx if hasattr(scene, "xsx") else None
    return {
        "blender_version": bpy.app.version_string,
        "addon_version": ".".join(str(v) for v in ADDON_VERSION),
        "background": bool(bpy.app.background),
        "filepath": bpy.data.filepath or "",
        "dirty": bool(bpy.data.is_dirty),
        "scene_name": scene.name,
        "project_name": props.project_name if props else "",
        "project_type": props.project_type if props else "",
        "project_root": props.project_root if props else "",
        "workspace_name": props.workspace_name if props else "",
        "frame_current": scene.frame_current,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps / scene.render.fps_base,
        "object_count": len(scene.objects),
        "selection": _selection_state(scene),
        "render": _render.status(),
        "ipc": _server.status() if _server is not None else
               {"running": False},
    }


def _save_project(params):
    scene = _scene()
    path = params.get("path") or bpy.data.filepath
    if not path and scene.xsx.project_root:
        path = os.path.join(bpy.path.abspath(scene.xsx.project_root),
                            "scenes", "project.blend")
    if not path:
        raise ipc.IPCValidationError(
            "no filepath: pass path or set a project root first")
    path = bpy.path.abspath(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=path)
    manifest = write_manifest(_scene(), path)
    return {"filepath": path, "manifest": manifest,
            "dirty": bool(bpy.data.is_dirty)}


def _open_blend(path):
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = _scene()
    result = {"filepath": bpy.data.filepath or path,
              "scene_name": scene.name,
              "object_count": len(scene.objects)}
    if hasattr(scene, "xsx"):
        result["project_name"] = scene.xsx.project_name
        result["project_type"] = scene.xsx.project_type
    manifest_path = os.path.splitext(path)[0] + ".xsx.json"
    result["manifest"] = manifest_path if os.path.exists(manifest_path) \
        else None
    _refresh_window_props()
    return result


def _recovery_candidates():
    """Blender's own recovery files in its temp dir: quit.blend (last
    session) and autosave *.blend files, newest first."""
    tempdir = bpy.app.tempdir or ""
    candidates = []
    if tempdir and os.path.isdir(tempdir):
        for name in os.listdir(tempdir):
            if not name.lower().endswith(".blend"):
                continue
            path = os.path.join(tempdir, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            candidates.append({
                "path": path,
                "kind": "quit" if name == "quit.blend" else "autosave",
                "size": stat.st_size,
                "modified_at": stat.st_mtime,
            })
    candidates.sort(key=lambda c: c["modified_at"], reverse=True)
    return candidates


def _incomplete_render_jobs(scene):
    incomplete = []
    for job in scene.xsx.jobs:
        if not job.output_dir:
            continue
        expected = list(range(job.frame_start, job.frame_end + 1))
        missing = [f for f in expected
                   if not (os.path.exists(frame_path(job, f))
                           and os.path.getsize(frame_path(job, f)) > 0)]
        if missing and len(missing) < len(expected):
            incomplete.append({
                "job_name": job.name, "output_dir": job.output_dir,
                "frame_start": job.frame_start,
                "frame_end": job.frame_end,
                "frames_on_disk": len(expected) - len(missing),
                "missing_frames": missing,
                "resumable": True,
            })
    return incomplete


def _recovery_status():
    scene = _scene()
    return {
        "filepath": bpy.data.filepath or "",
        "dirty": bool(bpy.data.is_dirty),
        "tempdir": bpy.app.tempdir or "",
        "candidates": _recovery_candidates(),
        "render": _render.status(),
        "incomplete_render_jobs": _incomplete_render_jobs(scene)
        if hasattr(scene, "xsx") else [],
        "ipc": _server.status() if _server is not None else
               {"running": False},
    }


# ------------------------------------------------- scene workflow helpers

def _obj_or_error(name):
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise ipc.IPCError("object not found: %s" % name, code="not_found")
    return obj


def _vec(values):
    return [float(v) for v in values]


def _object_info(obj):
    info = {
        "name": obj.name, "type": obj.type,
        "location": _vec(obj.location),
        "rotation_euler": _vec(obj.rotation_euler),
        "scale": _vec(obj.scale),
        "world_location": _vec(obj.matrix_world.translation),
        "dimensions": _vec(obj.dimensions),
        "parent": obj.parent.name if obj.parent else None,
        "children": [c.name for c in obj.children],
        "collections": [c.name for c in obj.users_collection],
        "selected": bool(obj.select_get()),
        "hide_viewport": bool(obj.hide_viewport),
        "hide_render": bool(obj.hide_render),
        "role": getattr(getattr(obj, "xsx", None), "role", None),
        "modifiers": [{"name": m.name, "type": m.type}
                      for m in getattr(obj, "modifiers", [])],
        "constraints": [{"name": c.name, "type": c.type}
                        for c in getattr(obj, "constraints", [])],
    }
    data = getattr(obj, "data", None)
    if data is not None:
        info["data_name"] = getattr(data, "name", None)
        materials = getattr(data, "materials", None)
        if materials is not None:
            info["materials"] = [m.name if m else None
                                 for m in materials]
        keys = getattr(data, "shape_keys", None)
        if keys is not None:
            info["shape_keys"] = [
                {"name": k.name, "value": float(k.value)}
                for k in keys.key_blocks]
        if obj.type == 'ARMATURE':
            info["bones"] = [b.name for b in data.bones]
        if obj.type == 'CAMERA':
            info["lens"] = float(data.lens)
        if obj.type == 'LIGHT':
            info["light_kind"] = data.type
            info["energy"] = float(data.energy)
    if obj.type == 'MESH':
        info["vertex_groups"] = [g.name for g in obj.vertex_groups]
        info["vertices"] = len(obj.data.vertices)
    return info


def _collection(name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        _scene().collection.children.link(collection)
    return collection


def _move_to_collection(obj, name):
    collection = _collection(name)
    if obj.name not in collection.objects:
        collection.objects.link(obj)
    for parent in list(obj.users_collection):
        if parent != collection:
            parent.objects.unlink(obj)
    return collection


def _select_only(obj):
    for other in _scene().objects:
        other.select_set(other == obj)
    bpy.context.view_layer.objects.active = obj


def _primary(result):
    """Template builders return an object or (root, parts)."""
    if isinstance(result, (list, tuple)):
        return result[0] if result else None
    return result


def _rig_or_error(name=None):
    scene = _scene()
    rig = bpy.data.objects.get(name) if name else None
    if rig is None and hasattr(scene, "xsx") and scene.xsx.rig_name:
        rig = bpy.data.objects.get(scene.xsx.rig_name)
    if rig is None:
        rig = next((o for o in scene.objects
                    if o.type == 'ARMATURE'), None)
    if rig is None or rig.type != 'ARMATURE':
        raise ipc.IPCError("no armature rig found", code="not_found")
    return rig


def _mesh_or_error(name=None):
    scene = _scene()
    mesh = bpy.data.objects.get(name) if name else None
    if mesh is None and hasattr(scene, "xsx") \
            and scene.xsx.character_name:
        mesh = bpy.data.objects.get(scene.xsx.character_name)
    if mesh is None:
        active = bpy.context.view_layer.objects.active
        mesh = active if active is not None \
            and active.type == 'MESH' else None
    if mesh is None or mesh.type != 'MESH':
        raise ipc.IPCError("no mesh found", code="not_found")
    return mesh


def _build_rig(name, kind, custom_spec=None):
    if kind == 'CUSTOM':
        try:
            bones = rigging.parse_custom_bones(custom_spec or "")
        except ValueError as exc:
            raise ipc.IPCValidationError(str(exc))
    else:
        bones = rigging.SKELETONS[kind]()
    rig = rigging.build_armature(bpy.context, name, bones)
    if kind == 'HUMANOID':
        rigging.setup_humanoid_ik(rig)
    elif kind == 'QUADRUPED':
        rigging.setup_quadruped_ik(rig)
    elif kind == 'MECHANICAL':
        rigging.add_ik(rig, "forearm", "IK_wrist", "pole_arm")
    return rig


def _timeline_state(scene):
    return {
        "frame_current": scene.frame_current,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps / scene.render.fps_base,
        "camera": scene.camera.name if scene.camera else None,
        "markers": [{"name": m.name, "frame": m.frame,
                     "camera": m.camera.name if m.camera else None}
                    for m in scene.timeline_markers],
        "shots": [{"name": s.name, "camera_name": s.camera_name,
                   "frame_start": s.frame_start,
                   "frame_end": s.frame_end, "lens": float(s.lens)}
                  for s in scene.xsx.shots] if hasattr(scene, "xsx")
                 else [],
    }


def _sim_cache_state(scene, only_object=None):
    caches = []
    for obj in scene.objects:
        if only_object and obj.name != only_object:
            continue
        for mod in getattr(obj, "modifiers", []):
            cache = getattr(mod, "point_cache", None)
            if cache is None and mod.type == 'PARTICLE_SYSTEM':
                cache = mod.particle_system.point_cache
            if cache is not None:
                caches.append({
                    "object": obj.name, "modifier": mod.name,
                    "type": mod.type,
                    "is_baked": bool(cache.is_baked),
                    "frame_start": cache.frame_start,
                    "frame_end": cache.frame_end})
    world = scene.rigidbody_world
    if world is not None and not only_object:
        cache = world.point_cache
        caches.append({
            "object": None, "modifier": "Rigid Body World",
            "type": "RIGID_BODY_WORLD",
            "is_baked": bool(cache.is_baked),
            "frame_start": cache.frame_start,
            "frame_end": cache.frame_end})
    entries = simulation_ops.scene_simulation_entries(scene)
    if only_object:
        entries = [e for e in entries if e["object"] == only_object]
    return {"entries": entries, "caches": caches,
            "baked": sum(1 for c in caches if c["is_baked"]),
            "cache_count": len(caches)}


_SIM_OPERATORS = {
    "rigid": "add_rigid_body", "cloth": "add_cloth",
    "hair": "add_hair", "particles": "add_particles",
    "collision": "add_collision", "soft": "add_soft_body",
}

_ASSET_KIND_BY_EXT = {}
for _ext in (".obj", ".fbx", ".gltf", ".glb", ".blend"):
    _ASSET_KIND_BY_EXT[_ext] = "model"
for _ext in (".png", ".jpg", ".jpeg", ".webp", ".exr", ".tif", ".tiff"):
    _ASSET_KIND_BY_EXT[_ext] = "image"
for _ext in (".wav", ".mp3", ".ogg", ".flac", ".m4a"):
    _ASSET_KIND_BY_EXT[_ext] = "audio"
for _ext in (".mp4", ".mov", ".mkv", ".webm"):
    _ASSET_KIND_BY_EXT[_ext] = "video"
for _ext in (".ttf", ".otf"):
    _ASSET_KIND_BY_EXT[_ext] = "font"


def _asset_import(scene, params):
    path = bpy.path.abspath(params["path"])
    if not os.path.isfile(path):
        raise ipc.IPCError("asset file not found: %s" % path,
                           code="not_found")
    ext = os.path.splitext(path)[1].lower()
    kind = _ASSET_KIND_BY_EXT[ext]
    name = params.get("name") or os.path.splitext(
        os.path.basename(path))[0]
    location = params.get("location") or [0, 0, 0]
    objects, strip = [], None
    if kind == "model":
        imported = mesh_authoring.import_asset_file(bpy.context, path)
        roots = [o for o in imported if o.parent is None] or imported
        for obj in roots:
            obj.location = [obj.location[i] + location[i]
                            for i in range(3)]
        if params.get("name") and len(roots) == 1:
            roots[0].name = name
        objects = imported
    elif kind == "image":
        image = bpy.data.images.load(path, check_existing=True)
        obj = bpy.data.objects.new(name, None)
        scene.collection.objects.link(obj)
        obj.empty_display_type = 'IMAGE'
        obj.data = image
        obj.location = location
        objects = [obj]
    elif kind == "font":
        curve = bpy.data.curves.new(name, 'FONT')
        curve.body = params.get("text") or name
        curve.font = bpy.data.fonts.load(path)
        obj = bpy.data.objects.new(name, curve)
        scene.collection.objects.link(obj)
        obj.location = location
        objects = [obj]
    elif kind == "audio":
        result = bpy.ops.xsx.add_audio_clip(
            filepath=path, name=name, channel=params["channel"],
            frame_start=params["frame_start"])
        if 'FINISHED' not in result:
            raise ipc.IPCError("audio import failed",
                               code="handler_error")
        strip = {"name": name, "channel": params["channel"],
                 "frame_start": params["frame_start"], "kind": "audio"}
    elif kind == "video":
        if scene.sequence_editor is None:
            scene.sequence_editor_create()
        movie = scene.sequence_editor.strips.new_movie(
            name, path, params["channel"], params["frame_start"])
        strip = {"name": movie.name, "channel": params["channel"],
                 "frame_start": movie.frame_final_start,
                 "frame_end": movie.frame_final_end, "kind": "video"}
    if params.get("collection"):
        for obj in objects:
            _move_to_collection(obj, params["collection"])
    if hasattr(scene, "xsx"):
        item = scene.xsx.assets.add()
        item.name = name
        item.kind = 'FILE'
        item.path = path
        item.object_name = objects[0].name if objects else ""
        item.category = params.get("category") \
            or params.get("collection") or "Assets"
    return {"kind": kind, "path": path, "name": name,
            "objects": [_object_info(o) for o in objects],
            "strip": strip}


# -------------------------------------------------------------- command impl

def execute_command(command, params):
    """Execute one allowlisted command.  Caller guarantees the right
    thread (main in GUI, serialized inline in background)."""
    global _last_sync_hash
    params = ipc.validate_params(command, params)
    scene = _scene()
    if command == "ping":
        return {"pong": True, "protocol": ipc.PROTOCOL_VERSION,
                "time": time.time(),
                "blender_version": bpy.app.version_string}
    if command == "status":
        return _status()
    if command == "selection.get":
        return _selection_state(scene)
    if command == "selection.set":
        return _set_selection(scene, params["names"],
                              params.get("active"))
    if command == "sync.get_state":
        state = _sync_state(scene)
        _last_sync_hash = state["hash"]
        return state
    if command == "sync.apply_state":
        current = _sync_state(scene)
        expected = params.get("expected_hash")
        if expected and expected != current["hash"]:
            raise ipc.IPCError(
                "sync conflict: Blender state changed since %s "
                "(now %s); re-fetch before applying"
                % (expected[:12], current["hash"][:12]),
                code="sync_conflict")
        state = params["state"]
        if "project_name" in state:
            scene.xsx.project_name = state["project_name"]
        if "frame_start" in state:
            scene.frame_start = state["frame_start"]
        if "frame_end" in state:
            scene.frame_end = max(scene.frame_start, state["frame_end"])
        if "fps" in state:
            fps = state["fps"]
            scene.render.fps = max(1, round(fps))
            scene.render.fps_base = scene.render.fps / fps
        if "frame_current" in state:
            scene.frame_set(max(scene.frame_start,
                                min(scene.frame_end,
                                    state["frame_current"])))
        if "selection" in state or "active_object" in state:
            _set_selection(scene, state.get("selection") or
                           _selected_names(scene),
                           state.get("active_object"))
        new_state = _sync_state(scene)
        _last_sync_hash = new_state["hash"]
        return new_state
    if command == "project.save":
        return _save_project(params)
    if command == "project.open":
        path = bpy.path.abspath(params["path"])
        if path.lower().endswith(".xsx.json"):
            blend = path[:-len(".xsx.json")] + ".blend"
            if not os.path.exists(blend):
                raise ipc.IPCError(
                    "manifest %s has no sibling .blend (%s)"
                    % (path, blend), code="project_blend_missing")
            path = blend
        if not os.path.exists(path):
            raise ipc.IPCError("project file not found: %s" % path,
                               code="not_found")
        if params.get("save_current_first") and bpy.data.is_dirty \
                and bpy.data.filepath:
            _save_project({})
        return _open_blend(path)
    if command == "project.reload":
        path = bpy.data.filepath
        if not path or not os.path.exists(path):
            raise ipc.IPCError(
                "nothing to reload: current file was never saved",
                code="not_found")
        if params.get("save_first") and bpy.data.is_dirty:
            _save_project({})
        return _open_blend(path)
    if command == "render.start":
        # Never block the main thread: pump()/timer steps one frame
        # at a time so render.cancel and status stay responsive.
        status = _render.start(scene, params)
        if params.get("wait"):
            status["wait_ignored"] = (
                "render steps on the main thread; poll render.status")
        return status
    if command == "render.status":
        return _render.status()
    if command == "render.cancel":
        return _render.cancel()
    if command == "recovery.status":
        return _recovery_status()
    if command == "recovery.restore":
        candidates = _recovery_candidates()
        path = params.get("path")
        if path:
            path = os.path.abspath(bpy.path.abspath(path))
            allowed = {os.path.abspath(c["path"]) for c in candidates}
            if path not in allowed:
                raise ipc.IPCValidationError(
                    "recovery.restore only opens Blender recovery "
                    "files in %s; use project.open for other files"
                    % (bpy.app.tempdir or "the temp dir"))
        elif candidates:
            path = candidates[0]["path"]
        else:
            raise ipc.IPCError("no recovery file available",
                               code="not_found")
        if bpy.data.is_dirty and not params.get("force"):
            raise ipc.IPCError(
                "current file has unsaved changes; save first or "
                "pass force=true", code="dirty")
        result = _open_blend(path)
        result["recovered_from"] = path
        result["note"] = ("recovered file lives in the temp dir; "
                          "project.save to a real path to keep it")
        return result
    if command == "object.list":
        objects = list(scene.objects)
        if params.get("type"):
            objects = [o for o in objects if o.type == params["type"]]
        if params.get("collection"):
            objects = [o for o in objects if params["collection"]
                       in [c.name for c in o.users_collection]]
        if params.get("selected_only"):
            objects = [o for o in objects if o.select_get()]
        total = len(objects)
        return {"objects": [_object_info(o)
                            for o in objects[:params["limit"]]],
                "count": min(total, params["limit"]), "total": total}
    if command == "object.inspect":
        return _object_info(_obj_or_error(params["name"]))
    if command == "object.add":
        kind, size = params["kind"], params.get("size")
        location = params["location"]
        if kind == "CAMERA":
            obj = camera_ops.create_camera(
                bpy.context, params.get("name") or "XSX_Camera",
                location)
        elif kind == "LIGHT":
            obj = materials_lighting.create_light(
                bpy.context, params.get("name") or "XSX_Light",
                'AREA', location, 600.0)
        elif kind == "EMPTY":
            obj = bpy.data.objects.new(
                params.get("name") or "XSX_Empty", None)
            scene.collection.objects.link(obj)
            obj.empty_display_type = 'PLAIN_AXES'
            obj.location = location
        else:
            ops = {
                "CUBE": (bpy.ops.mesh.primitive_cube_add,
                         {"size": size} if size else {}),
                "SPHERE": (bpy.ops.mesh.primitive_uv_sphere_add,
                           {"radius": size} if size else {}),
                "CYLINDER": (bpy.ops.mesh.primitive_cylinder_add,
                             {"radius": size} if size else {}),
                "CONE": (bpy.ops.mesh.primitive_cone_add,
                         {"radius1": size} if size else {}),
                "TORUS": (bpy.ops.mesh.primitive_torus_add,
                          {"major_radius": size,
                           "minor_radius": size * 0.25} if size else {}),
                "PLANE": (bpy.ops.mesh.primitive_plane_add,
                          {"size": size} if size else {}),
            }
            op, kwargs = ops[kind]
            op(location=location, **kwargs)
            obj = bpy.context.view_layer.objects.active
            if params.get("name"):
                obj.name = params["name"]
        if params.get("rotation_euler"):
            obj.rotation_euler = params["rotation_euler"]
        if params.get("scale"):
            obj.scale = params["scale"]
        if params.get("collection"):
            _move_to_collection(obj, params["collection"])
        _select_only(obj)
        return _object_info(obj)
    if command == "object.transform":
        obj = _obj_or_error(params["name"])
        frame = params.get("frame", scene.frame_current)
        for key in ("location", "rotation_euler", "scale"):
            if key in params:
                setattr(obj, key, params[key])
                if params.get("keyframe"):
                    obj.keyframe_insert(key, frame=frame)
        bpy.context.view_layer.update()
        info = _object_info(obj)
        info["keyframed"] = bool(params.get("keyframe"))
        info["frame"] = frame
        return info
    if command == "object.organize":
        done, missing = [], []
        parent = None
        if params.get("parent"):
            parent = _obj_or_error(params["parent"])
        for name in params["names"]:
            obj = bpy.data.objects.get(name)
            if obj is None:
                missing.append(name)
                continue
            if params.get("collection"):
                _move_to_collection(obj, params["collection"])
            if parent is not None:
                ancestor, cycle = parent, False
                while ancestor is not None:
                    if ancestor == obj:
                        cycle = True
                        break
                    ancestor = ancestor.parent
                if cycle:
                    raise ipc.IPCValidationError(
                        "parenting %s under %s would create a cycle"
                        % (name, parent.name))
                world = obj.matrix_world.copy()
                obj.parent = parent
                obj.matrix_parent_inverse = \
                    parent.matrix_world.inverted()
                obj.matrix_basis = world
            elif params.get("unparent"):
                world = obj.matrix_world.copy()
                obj.parent = None
                obj.matrix_basis = world
            if "hide_viewport" in params:
                obj.hide_viewport = params["hide_viewport"]
            if "hide_render" in params:
                obj.hide_render = params["hide_render"]
            if "select" in params:
                obj.select_set(params["select"])
                if params["select"]:
                    bpy.context.view_layer.objects.active = obj
            done.append(_object_info(obj))
        return {"objects": done, "missing": missing}
    if command == "object.delete":
        deleted, missing = [], []
        for name in params["names"]:
            obj = bpy.data.objects.get(name)
            if obj is None:
                missing.append(name)
            else:
                bpy.data.objects.remove(obj, do_unlink=True)
                deleted.append(name)
        return {"deleted": deleted, "missing": missing}
    if command == "character.create":
        name = params.get("name") or "XSX_Character"
        kind = params["kind"]
        mesh = rig = None
        bind = "skipped"
        if params["with_mesh"]:
            if kind == "HUMANOID":
                mesh = mesh_authoring.build_template_character(
                    bpy.context, name)
            elif kind == "MECHANICAL":
                mesh = _primary(mesh_authoring.build_mechanical(
                    bpy.context, name))
            else:
                mesh = _primary(mesh_authoring.build_creature(
                    bpy.context, name, kind=kind))
        if params["with_rig"]:
            rig = _build_rig(name + "_Rig", kind)
            if mesh is not None and kind == "HUMANOID":
                result = bpy.ops.xsx.bind_mesh_to_rig(
                    mesh_name=mesh.name, rig_name=rig.name)
                bind = "bound" if 'FINISHED' in result else "failed"
            elif mesh is not None:
                bind = ("skipped: template vertex groups do not match "
                        "this skeleton; use auto weights")
        anchor = rig or mesh
        if anchor is not None and any(params["location"]):
            anchor.location = [anchor.location[i]
                               + params["location"][i] for i in range(3)]
        if mesh is not None:
            scene.xsx.character_name = mesh.name
        return {"name": name, "kind": kind, "bind": bind,
                "mesh": _object_info(mesh) if mesh else None,
                "rig": _object_info(rig) if rig else None}
    if command == "rig.create":
        rig = _build_rig(params.get("name") or "XSX_Rig",
                         params["kind"], params.get("custom_spec"))
        return _object_info(rig)
    if command == "rig.ik_fk":
        rig = _rig_or_error(params.get("rig"))
        limb_bones = {"ARM_L": "forearm.L", "ARM_R": "forearm.R",
                      "LEG_L": "shin.L", "LEG_R": "shin.R"}
        bone_name = params.get("bone") or limb_bones[params["limb"]]
        pose_bone = rig.pose.bones.get(bone_name)
        if pose_bone is None:
            raise ipc.IPCError("bone not found: %s" % bone_name,
                               code="not_found")
        changed = 0
        for con in pose_bone.constraints:
            if con.type == 'IK':
                con.influence = params["ik_amount"]
                changed += 1
        if not changed:
            raise ipc.IPCError(
                "bone %s has no IK constraint" % bone_name,
                code="not_found")
        if params.get("limb") and hasattr(scene, "xsx"):
            setattr(scene.xsx,
                    {"ARM_L": "ik_arm_l", "ARM_R": "ik_arm_r",
                     "LEG_L": "ik_leg_l",
                     "LEG_R": "ik_leg_r"}[params["limb"]],
                    params["ik_amount"])
        return {"rig": rig.name, "bone": bone_name,
                "ik_amount": params["ik_amount"],
                "constraints_changed": changed}
    if command == "rig.attach_prop":
        prop = _obj_or_error(params["prop"])
        if params.get("detach"):
            result = bpy.ops.xsx.detach_prop(prop_name=prop.name)
            return {"prop": prop.name, "attached": False,
                    "ok": 'FINISHED' in result}
        rig = _rig_or_error(params.get("rig"))
        scene.xsx.rig_name = rig.name
        result = bpy.ops.xsx.attach_prop_to_hand(
            prop_name=prop.name, side=params["side"],
            bone_name=params.get("bone") or "")
        if 'FINISHED' not in result:
            raise ipc.IPCError(
                "attach failed: check hand bone exists on %s" % rig.name,
                code="handler_error")
        return {"prop": prop.name, "attached": True, "rig": rig.name,
                "bone": params.get("bone")
                or ("hand." + params["side"])}
    if command in ("shapekey.list", "shapekey.add", "shapekey.set"):
        mesh = _mesh_or_error(params.get("mesh"))
        if command == "shapekey.add":
            if mesh.data.shape_keys is None:
                mesh.shape_key_add(name="Basis")
            if params["key"] not in mesh.data.shape_keys.key_blocks:
                mesh.shape_key_add(name=params["key"])
        if command == "shapekey.set":
            keys = mesh.data.shape_keys
            if keys is None or params["key"] not in keys.key_blocks:
                raise ipc.IPCError(
                    "shape key %r not found on %s"
                    % (params["key"], mesh.name), code="not_found")
            block = keys.key_blocks[params["key"]]
            block.value = params["value"]
            if params.get("keyframe"):
                block.keyframe_insert(
                    "value",
                    frame=params.get("frame", scene.frame_current))
        keys = mesh.data.shape_keys
        return {"mesh": mesh.name,
                "shape_keys": [{"name": k.name, "value": float(k.value)}
                               for k in keys.key_blocks]
                if keys else []}
    if command == "camera.create":
        cam = camera_ops.create_camera(
            bpy.context, params.get("name") or "XSX_Camera",
            params["location"], target=params["target"],
            lens=params["lens"])
        if params["set_active"]:
            scene.camera = cam
        _select_only(cam)
        return _object_info(cam)
    if command == "shot.list":
        return {"shots": _timeline_state(scene)["shots"],
                "camera": scene.camera.name if scene.camera else None}
    if command == "shot.create":
        result = bpy.ops.xsx.create_shot(
            name=params["name"], frame_start=params["frame_start"],
            frame_end=params["frame_end"], lens=params["lens"],
            distance=params["distance"], height=params["height"],
            angle_deg=params["angle_deg"], target_z=params["target_z"])
        if 'FINISHED' not in result:
            raise ipc.IPCError("shot creation failed",
                               code="handler_error")
        return {"shots": _timeline_state(scene)["shots"],
                "camera": scene.camera.name if scene.camera else None}
    if command == "shot.activate":
        index = next((i for i, s in enumerate(scene.xsx.shots)
                      if s.name == params["name"]), None)
        if index is None:
            raise ipc.IPCError("shot not found: %s" % params["name"],
                               code="not_found")
        result = bpy.ops.xsx.activate_shot(index=index)
        if 'FINISHED' not in result:
            raise ipc.IPCError("shot activation failed",
                               code="handler_error")
        return {"shot": params["name"],
                "camera": scene.camera.name if scene.camera else None,
                "frame_current": scene.frame_current}
    if command == "material.apply":
        if params.get("names"):
            targets = [bpy.data.objects.get(n) for n in params["names"]]
            missing = [n for n, o in zip(params["names"], targets)
                       if o is None]
            targets = [o for o in targets if o is not None]
        else:
            targets = [o for o in scene.objects if o.select_get()] \
                or [bpy.context.view_layer.objects.active]
            targets = [o for o in targets if o is not None]
            missing = []
        if not targets:
            raise ipc.IPCError("no target objects for material",
                               code="not_found")
        material = materials_lighting.make_material(
            params.get("name") or ("XSX_" + params["preset"]),
            params["preset"],
            base_color=tuple(params["base_color"])
            if params.get("base_color") else None)
        applied = [o.name for o in targets
                   if materials_lighting.assign_material(o, material)]
        return {"material": material.name, "preset": params["preset"],
                "applied": applied, "missing": missing,
                "skipped": [o.name for o in targets
                            if o.name not in applied]}
    if command == "lighting.apply":
        result = bpy.ops.xsx.lighting_preset(
            preset=params["preset"],
            replace='REPLACE' if params["replace"] else 'KEEP')
        if 'FINISHED' not in result:
            raise ipc.IPCError("lighting preset failed",
                               code="handler_error")
        return {"preset": params["preset"],
                "lights": [_object_info(o) for o in scene.objects
                           if o.type == 'LIGHT']}
    if command == "light.add":
        count = sum(1 for o in scene.objects if o.type == 'LIGHT')
        light = materials_lighting.create_light(
            bpy.context, params.get("name")
            or ("XSX_Light_%02d" % (count + 1)),
            params["kind"], params["location"], params["energy"],
            color=tuple(params["color"]) if params.get("color")
            else (1, 1, 1),
            target=params["target"], size=params["size"])
        _select_only(light)
        return _object_info(light)
    if command == "timeline.get":
        return _timeline_state(scene)
    if command == "timeline.set":
        if "frame_start" in params:
            scene.frame_start = params["frame_start"]
        if "frame_end" in params:
            scene.frame_end = max(scene.frame_start,
                                  params["frame_end"])
        if "fps" in params:
            scene.render.fps = max(1, round(params["fps"]))
            scene.render.fps_base = scene.render.fps / params["fps"]
        if "frame_current" in params:
            scene.frame_set(max(scene.frame_start,
                                min(scene.frame_end,
                                    params["frame_current"])))
        return _timeline_state(scene)
    if command == "code.execute":
        name = params.get("name") or "XSX_DesktopScript.py"
        text = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        text.clear()
        text.write(params["source"])
        ok, output = code_runner.run_code_text(bpy.context, name)
        return {"ok": ok, "name": name,
                "output": output[-8000:],
                "output_truncated": len(output) > 8000}
    if command == "simulation.apply":
        kind, settings = params["kind"], dict(params["settings"])
        if kind == "wind":
            location = settings.pop("location", [0, 0, 1])
            direction = settings.pop("direction", None)
            bpy.ops.object.effector_add(type='WIND', location=location)
            wind = bpy.context.view_layer.objects.active
            wind.name = params.get("name") or "XSX_Wind"
            if "strength" in settings:
                wind.field.strength = settings["strength"]
            if "noise" in settings:
                wind.field.noise = settings["noise"]
            if "flow" in settings:
                wind.field.flow = settings["flow"]
            if "seed" in settings:
                wind.field.seed = int(settings["seed"])
            if direction:
                camera_ops.look_at(
                    wind, [location[i] + direction[i]
                           for i in range(3)])
            info = _object_info(wind)
            info["field_type"] = wind.field.type
            info["strength"] = float(wind.field.strength)
            return {"kind": kind, "object": info,
                    "note": "wind force field; affects cloth/hair/"
                            "particles/soft bodies in its range"}
        obj = _obj_or_error(params["object"])
        if obj.type != 'MESH':
            raise ipc.IPCValidationError(
                "simulation.apply needs a mesh, %s is %s"
                % (obj.name, obj.type))
        _select_only(obj)
        operator = getattr(bpy.ops.xsx, _SIM_OPERATORS[kind])
        try:
            result = operator(**settings)
        except TypeError as exc:
            raise ipc.IPCValidationError(
                "bad %s settings: %s" % (kind, exc))
        if 'FINISHED' not in result:
            raise ipc.IPCError(
                "%s setup failed on %s (see Blender report)"
                % (kind, obj.name), code="handler_error")
        state = _sim_cache_state(scene, only_object=obj.name)
        return {"kind": kind, "object": _object_info(obj),
                "entries": state["entries"], "caches": state["caches"]}
    if command == "simulation.bake":
        action = params["action"]
        note = ("Blender point-cache bake operators are scene-wide; "
                "object only filters the reported entries")
        if action in ("bake", "invalidate", "rebake"):
            try:
                if action in ("invalidate", "rebake"):
                    bpy.ops.ptcache.free_bake_all()
                if action in ("bake", "rebake"):
                    bpy.ops.ptcache.bake_all()
            except RuntimeError as exc:
                raise ipc.IPCError(
                    "point-cache %s failed: %s" % (action, exc),
                    code="bake_failed")
        state = _sim_cache_state(scene,
                                 only_object=params.get("object"))
        state["action"] = action
        state["note"] = note
        return state
    if command == "asset.import":
        return _asset_import(scene, params)
    raise ipc.IPCValidationError("unknown command %r" % command,
                                 code="unknown_command")


# ------------------------------------------------------- dispatch / server

class _Pending:
    __slots__ = ("command", "params", "event", "result", "error",
                 "abandoned")

    def __init__(self, command, params):
        self.command = command
        self.params = params
        self.event = threading.Event()
        self.result = None
        self.error = None
        self.abandoned = False


def _socket_handler(command, params):
    """Called on a connection thread by ipc_protocol's server.
    Only enqueues -- bpy execution happens in pump() on the main
    thread (GUI timer, or serve_forever() in background mode)."""
    pending = _Pending(command, params)
    _queue.put(pending)
    _ensure_timer()
    if not pending.event.wait(_COMMAND_TIMEOUT):
        pending.abandoned = True
        raise ipc.IPCTimeoutError(
            "%s was not executed on the main thread within %.0fs "
            "(Blender busy or modal?)" % (command, _COMMAND_TIMEOUT))
    if pending.error is not None:
        raise pending.error
    return pending.result


def pump(max_items=None):
    """Execute queued commands + one render step.  Timer callback in
    GUI sessions; callable directly from headless scripts/tests."""
    done = 0
    while max_items is None or done < max_items:
        try:
            pending = _queue.get_nowait()
        except queue.Empty:
            break
        done += 1
        if pending.abandoned:
            continue
        try:
            with _exec_lock:
                pending.result = execute_command(pending.command,
                                                 pending.params)
        except BaseException as exc:  # relayed to the waiting client
            pending.error = exc
        finally:
            pending.event.set()
            _refresh_window_props(last_command=pending.command,
                                  last_error="" if pending.error is None
                                  else str(pending.error))
    if _render.running:
        with _exec_lock:
            _render.step()
    return done


def serve_forever(poll_interval=0.01):
    """Background-mode main loop: pump commands + render steps until
    the server stops.  This is what keeps `blender -b` alive as a
    desktop backend; returns when stop_server() is called (e.g. via
    unregister) or on KeyboardInterrupt."""
    if _server is None or not _server.running:
        start_server()
    try:
        while _server is not None and _server.running:
            pump()
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        stop_server()


def _timer():
    global _timer_running
    try:
        pump()
    except Exception:
        pass  # a timer exception must not kill the dispatch loop
    if (_server is not None and _server.running) or _render.running \
            or not _queue.empty():
        return _TIMER_INTERVAL
    _timer_running = False
    return None


def _ensure_timer():
    global _timer_running
    if bpy.app.background or _timer_running:
        return
    if not bpy.app.timers.is_registered(_timer):
        bpy.app.timers.register(_timer, first_interval=_TIMER_INTERVAL,
                                persistent=True)
    _timer_running = True


def _refresh_window_props(last_command=None, last_error=None):
    try:
        props = bpy.context.window_manager.xsx
    except Exception:
        return
    if _server is not None and _server.running:
        props.ipc_running = True
        props.ipc_host = _server.host
        props.ipc_port = _server.port or 0
        props.ipc_session_path = _server.session_path or ""
        props.ipc_status = "listening %s:%d (auth required)" % (
            _server.host, _server.port or 0)
        if last_command is None:
            last_command = _server.last_command or ""
        if last_error is None:
            last_error = _server.last_error or ""
    else:
        props.ipc_running = False
        props.ipc_port = 0
        props.ipc_status = "stopped"
    if last_command is not None:
        props.ipc_last_command = last_command
    if last_error is not None:
        props.ipc_last_error = last_error
    if _last_sync_hash:
        props.desktop_sync_hash = _last_sync_hash


def start_server(session_path=None):
    """Start (or return the running) IPC server with a fresh token."""
    global _server
    if _server is not None and _server.running:
        return _server
    session_path = session_path or ipc.default_session_path()
    _server = ipc.BlenderIPCServer(_socket_handler,
                                   session_path=session_path)
    _server.start()
    _ensure_timer()
    _refresh_window_props(last_error="")
    return _server


def stop_server():
    global _server
    if _server is not None:
        _server.stop()
        _server = None
    _refresh_window_props()


def rotate_token():
    """Stop and restart with a new random token (old clients and any
    leaked session file stop working immediately)."""
    session_path = _server.session_path if _server is not None else None
    stop_server()
    return start_server(session_path=session_path)


def server_status():
    status = _server.status() if _server is not None else {"running": False}
    status["render"] = _render.status()
    status["queued_commands"] = _queue.qsize()
    return status


@persistent
def _on_load(_filepath):
    # File loads clear non-persistent timers/handlers; ours are
    # persistent, but re-assert the timer + panel state either way.
    _ensure_timer()
    _refresh_window_props()


# ---------------------------------------------------------------- operators

class XSX_OT_ipc_start(Operator):
    bl_idname = "xsx.ipc_start"
    bl_label = "Start Desktop Link"
    bl_options = {'REGISTER'}
    session_path: StringProperty(
        name="Session File (blank=default)", subtype='FILE_PATH')

    def execute(self, context):
        try:
            server = start_server(
                session_path=bpy.path.abspath(self.session_path)
                if self.session_path else None)
        except Exception as exc:
            self.report({'ERROR'}, "Desktop link failed: %s" % exc)
            return {'CANCELLED'}
        self.report({'INFO'}, "Desktop link listening %s:%d, session %s"
                    % (server.host, server.port, server.session_path))
        return {'FINISHED'}


class XSX_OT_ipc_stop(Operator):
    bl_idname = "xsx.ipc_stop"
    bl_label = "Stop Desktop Link"
    bl_options = {'REGISTER'}

    def execute(self, context):
        stop_server()
        self.report({'INFO'}, "Desktop link stopped")
        return {'FINISHED'}


class XSX_OT_ipc_rotate_token(Operator):
    bl_idname = "xsx.ipc_rotate_token"
    bl_label = "Rotate Session Token"
    bl_options = {'REGISTER'}

    def execute(self, context):
        server = rotate_token()
        self.report({'INFO'}, "New session token; listening %s:%d"
                    % (server.host, server.port))
        return {'FINISHED'}


class XSX_OT_ipc_refresh_status(Operator):
    bl_idname = "xsx.ipc_refresh_status"
    bl_label = "Refresh Desktop Link Status"
    bl_options = {'REGISTER'}

    def execute(self, context):
        _refresh_window_props()
        status = server_status()
        self.report({'INFO'}, "Desktop link %s render=%s queued=%d" % (
            "running %s:%s" % (status.get("host"), status.get("port"))
            if status.get("running") else "stopped",
            status["render"]["state"], status["queued_commands"]))
        return {'FINISHED'}


class XSX_OT_desktop_sync_snapshot(Operator):
    bl_idname = "xsx.desktop_sync_snapshot"
    bl_label = "Snapshot Sync State"
    bl_options = {'REGISTER'}

    def execute(self, context):
        global _last_sync_hash
        state = _sync_state(context.scene)
        _last_sync_hash = state["hash"]
        _refresh_window_props()
        self.report({'INFO'}, "Sync state %s… objects=%d selection=%s" % (
            state["hash"][:12], len(state["objects"]),
            ",".join(state["selection"]) or "none"))
        return {'FINISHED'}


class XSX_OT_render_cancel(Operator):
    bl_idname = "xsx.render_cancel"
    bl_label = "Cancel Render"
    bl_options = {'REGISTER'}

    def execute(self, context):
        status = _render.cancel()
        if status["state"] == "idle":
            self.report({'WARNING'}, "No IPC render is running")
            return {'CANCELLED'}
        self.report({'INFO'}, "Cancelling render %s at frame %d" % (
            status["job_name"], status["current_frame"]))
        return {'FINISHED'}


class XSX_OT_recovery_check(Operator):
    bl_idname = "xsx.recovery_check"
    bl_label = "Check Recovery"
    bl_options = {'REGISTER'}

    def execute(self, context):
        status = _recovery_status()
        candidates = status["candidates"]
        summary = ("%d recovery file(s)%s; %d resumable render job(s)"
                   % (len(candidates),
                      ", newest %s" % candidates[0]["path"]
                      if candidates else "",
                      len(status["incomplete_render_jobs"])))
        try:
            context.window_manager.xsx.recovery_status = summary
        except Exception:
            pass
        self.report({'INFO'}, summary)
        return {'FINISHED'}


class XSX_OT_recovery_restore(Operator):
    bl_idname = "xsx.recovery_restore"
    bl_label = "Restore Latest Recovery File"
    bl_options = {'REGISTER'}
    force: BoolProperty(name="Discard Unsaved Changes", default=False)

    def execute(self, context):
        try:
            result = execute_command("recovery.restore",
                                     {"force": self.force})
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, "Recovered %s" % result["recovered_from"])
        return {'FINISHED'}


CLASSES = (XSX_OT_ipc_start, XSX_OT_ipc_stop, XSX_OT_ipc_rotate_token,
           XSX_OT_ipc_refresh_status, XSX_OT_desktop_sync_snapshot,
           XSX_OT_render_cancel, XSX_OT_recovery_check,
           XSX_OT_recovery_restore)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    if os.environ.get("XSX_BLENDER_IPC_AUTOSTART") == "1":
        # Desktop-launched Blender: start with a fresh token and
        # publish it via the session file for the desktop to read.
        start_server()


def unregister():
    stop_server()  # never leave an orphan socket behind
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
