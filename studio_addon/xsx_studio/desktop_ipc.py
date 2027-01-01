"""Desktop comms: authenticated IPC server inside Blender.

The socket/thread/auth layer is ``ipc_protocol`` (vendored, identical
to ``xsx/blender_ipc.py`` on the desktop side).  This module is the
Blender side of the allowlisted commands:

    ping, status, project.open/save/reload, selection.get/set,
    sync.get_state/apply_state, render.start/status/cancel,
    recovery.status/restore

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

from . import ipc_protocol as ipc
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
            return {
                "state": self.state,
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
