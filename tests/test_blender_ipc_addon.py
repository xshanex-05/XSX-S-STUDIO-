"""Headless Blender test for the XSX desktop IPC link + GUI surface.

Run:
  ~/workspace/.tools/blender/blender -b --factory-startup \
      --python tests/test_blender_ipc_addon.py

Exits non-zero (via exception) on the first failed check and prints
XSX_IPC_TEST_PASS with the check count on success.  Importing this
file outside Blender is a no-op skip for plain pytest collection;
the protocol itself is covered by tests/test_blender_ipc.py.
"""
import importlib.util
import os
import socket
import sys
import tempfile
import threading
import time

try:
    import bpy
except ImportError:  # plain pytest collection outside Blender
    bpy = None

CHECKS = []


def check(name, condition, detail=""):
    CHECKS.append(name)
    print("XSX_CHECK %-42s %s %s"
          % (name, "ok" if condition else "FAIL", detail))
    if not condition:
        raise AssertionError("check failed: %s %s" % (name, detail))


def load_desktop_ipc(repo):
    """Desktop-side protocol copy, loaded by path like the desktop
    would import xsx.blender_ipc (without xsx/__init__ side effects
    inside Blender)."""
    path = os.path.join(repo, "xsx", "blender_ipc.py")
    spec = importlib.util.spec_from_file_location("xsx_desktop_ipc", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["xsx_desktop_ipc"] = module
    spec.loader.exec_module(module)
    return module


def main():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(repo, "studio_addon"))
    import xsx_studio
    from xsx_studio import desktop_ipc
    ipc = load_desktop_ipc(repo)
    xsx_studio.register()
    xsx_studio.register()  # idempotent: desktop launch expr may repeat
    tmp = tempfile.mkdtemp(prefix="xsx_ipc_test_")
    session_path = os.path.join(tmp, "session.json")
    try:
        run_checks(repo, tmp, session_path, desktop_ipc, ipc)
    finally:
        desktop_ipc.stop_server()
        xsx_studio.unregister()
    check("session file removed on stop",
          not os.path.exists(session_path))
    print("XSX_IPC_TEST_PASS checks=%d" % len(CHECKS))


def run_checks(repo, tmp, session_path, desktop_ipc, ipc):
    # --- GUI surface: operators + panels for every studio area -------
    for op in ("ipc_start", "ipc_stop", "ipc_rotate_token",
               "ipc_refresh_status", "desktop_sync_snapshot",
               "render_cancel", "recovery_check", "recovery_restore",
               "create_workspace", "create_project", "open_project",
               "save_project", "register_asset", "asset_select",
               "select_object", "parent_selected", "template",
               "lathe_profile", "curve_to_mesh", "add_modifier",
               "create_rig", "bind_mesh_to_rig", "ik_fk_switch",
               "foot_lock", "create_shot", "camera_orbit",
               "material_preset", "lighting_preset", "add_light",
               "insert_keyframe", "edit_keyframe", "push_clip_layer",
               "edit_clip", "add_cloth", "add_rigid_body",
               "sim_bake_manifest", "add_render_job", "run_render_job",
               "run_render_queue", "preview_render", "export_mp4"):
        check("operator xsx.%s" % op, hasattr(bpy.ops.xsx, op))
    for panel in ("XSX_PT_project", "XSX_PT_assets", "XSX_PT_hierarchy",
                  "XSX_PT_viewport", "XSX_PT_timeline", "XSX_PT_clips",
                  "XSX_PT_rig", "XSX_PT_camera",
                  "XSX_PT_material_lighting", "XSX_PT_code",
                  "XSX_PT_render", "XSX_PT_mesh", "XSX_PT_desktop",
                  "XSX_PT_properties", "XSX_PT_simulation",
                  "XSX_PT_timeline_editor", "XSX_PT_graph_editor",
                  "XSX_PT_nla_editor", "XSX_PT_text_editor"):
        check("panel %s" % panel, hasattr(bpy.types, panel))

    # --- project + objects -------------------------------------------
    bpy.ops.xsx.create_project(name="IPC Test", root=tmp,
                               project_type='CHARACTER',
                               art_direction="test", fps=24, frame_end=12)
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 1))
    hero = bpy.context.view_layer.objects.active
    hero.name = "Hero"
    bpy.ops.object.camera_add(location=(4, -6, 3))
    camera = bpy.context.view_layer.objects.active
    camera.name = "Cam"
    bpy.context.scene.camera = camera
    scene = bpy.context.scene
    check("window props exist (token-free display state)",
          hasattr(bpy.context.window_manager, "xsx"))

    # --- start server via the GUI operator ----------------------------
    bpy.ops.xsx.ipc_start(session_path=session_path)
    server = desktop_ipc._server
    check("server running loopback", server is not None
          and server.running and server.host == "127.0.0.1")
    check("session file written", os.path.exists(session_path))
    if os.name == "posix":
        check("session file owner-only",
              oct(os.stat(session_path).st_mode)[-3:] == "600")
    wm = bpy.context.window_manager.xsx
    check("panel state shows listening", wm.ipc_running
          and wm.ipc_port == server.port)

    # --- unauthenticated / wrong-token access refused -----------------
    raw = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    challenge = ipc.read_frame(raw)
    check("challenge issued", challenge["type"] == "challenge")
    ipc.write_frame(raw, {"type": "request", "id": 1,
                          "command": "status", "params": {}})
    reply = ipc.read_frame(raw)
    raw.close()
    check("unauthenticated command refused",
          reply["error"]["code"] == "unauthorized")
    bad = ipc.BlenderIPCClient("127.0.0.1", server.port,
                               ipc.generate_session_token())
    try:
        bad.connect()
        check("wrong token refused", False)
    except ipc.IPCAuthError:
        check("wrong token refused", True)
    check("auth failures counted", server.auth_failures >= 2,
          "failures=%d" % server.auth_failures)

    # --- authenticated desktop client ---------------------------------
    # bpy runs only on this (main) thread: client calls go on a worker
    # thread while the main thread pumps the command queue, exactly
    # like serve_forever() does for a desktop-launched backend.
    raw_client = ipc.BlenderIPCClient.from_session_file(session_path)
    raw_client.connect()

    def pumped(fn, *args, **kwargs):
        box = {}

        def run():
            try:
                box["result"] = fn(*args, **kwargs)
            except BaseException as exc:  # re-raised on main thread
                box["error"] = exc

        thread = threading.Thread(target=run)
        thread.start()
        while thread.is_alive():
            desktop_ipc.pump()
            time.sleep(0.002)
        thread.join()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    class PumpedClient:
        def __getattr__(self, name):
            attr = getattr(raw_client, name)
            if not callable(attr):
                return attr
            return lambda *a, **k: pumped(attr, *a, **k)

    client = PumpedClient()
    check("ping", client.ping()["pong"] is True)
    status = client.status()
    check("status project", status["project_name"] == "IPC Test",
          str(status.get("project_name")))
    check("status has no token", server.token not in str(status))

    result = client.set_selection(["Hero"], active="Hero")
    check("selection.set", result["names"] == ["Hero"]
          and result["active"] == "Hero")
    result = client.set_selection(["Hero", "Ghost"])
    check("selection.set reports missing", result["missing"] == ["Ghost"])
    check("selection.get", client.get_selection()["names"] == ["Hero"])

    # --- sync get/apply + optimistic concurrency ----------------------
    state = client.get_sync_state()
    check("sync state objects", "Hero" in state["objects"]
          and state["hash"])
    applied = client.apply_sync_state(
        {"project_name": "IPC Test Synced", "frame_current": 5,
         "selection": ["Cam"], "active_object": "Cam"},
        expected_hash=state["hash"])
    check("sync apply", applied["project_name"] == "IPC Test Synced"
          and applied["frame_current"] == 5
          and applied["selection"] == ["Cam"])
    try:
        client.apply_sync_state({"frame_current": 6},
                                expected_hash=state["hash"])
        check("stale sync hash conflicts", False)
    except ipc.IPCRemoteError as exc:
        check("stale sync hash conflicts", exc.code == "sync_conflict")

    # --- save / open / reload -----------------------------------------
    blend_path = os.path.join(tmp, "scenes", "ipc_test.blend")
    saved = client.save_project(blend_path)
    check("project.save", os.path.exists(blend_path)
          and os.path.exists(saved["manifest"]))
    with open(blend_path, "rb") as handle:
        check("token not saved into .blend",
              server.token.encode() not in handle.read())
    scene.xsx.project_name = "Unsaved Change"
    reloaded = client.reload_project()
    check("project.reload discards unsaved",
          bpy.context.scene.xsx.project_name == "IPC Test Synced",
          bpy.context.scene.xsx.project_name)
    opened = client.open_project(saved["manifest"])
    check("project.open via .xsx.json manifest",
          opened["filepath"].endswith("ipc_test.blend"))
    try:
        client.open_project(os.path.join(tmp, "missing.blend"))
        check("open missing project errors", False)
    except ipc.IPCRemoteError as exc:
        check("open missing project errors", exc.code == "not_found")
    check("server survives project open/reload", client.ping()["pong"])

    # --- render start/status/cancel (stepped on main thread) ---------
    render_dir = os.path.join(tmp, "renders", "ipc_preview")
    result = client.render_start(
        job_name="ipc_preview", frame_start=1, frame_end=2,
        output_dir=render_dir, resolution_x=16, resolution_y=16,
        samples=1, resume=True)
    check("render.start returns running (non-blocking)",
          result["state"] == "running", str(result))
    while desktop_ipc._render.running:
        desktop_ipc.pump()
    check("render frames on disk",
          os.path.getsize(os.path.join(
              render_dir, "ipc_preview_0001.png")) > 0
          and os.path.getsize(os.path.join(
              render_dir, "ipc_preview_0002.png")) > 0)
    check("render.status done", client.render_status()["state"] == "done")
    client.render_start(
        job_name="ipc_preview", frame_start=1, frame_end=2,
        output_dir=render_dir, resolution_x=16, resolution_y=16,
        samples=1, resume=True)
    while desktop_ipc._render.running:
        desktop_ipc.pump()
    resumed = client.render_status()
    check("render resume skips existing frames",
          resumed["skipped"] == 2 and resumed["rendered"] == 0,
          str(resumed))

    # Cancel lands between frames via a second command.
    client.render_start(
        job_name="cancel_me", frame_start=1, frame_end=50,
        output_dir=os.path.join(tmp, "renders", "cancel_me"),
        resolution_x=16, resolution_y=16, samples=1, resume=False)
    desktop_ipc.pump()  # one frame rendered
    cancelled = client.render_cancel()
    check("render.cancel accepted", cancelled["state"] == "cancelling")
    while desktop_ipc._render.running:
        desktop_ipc.pump()
    final = client.render_status()
    check("render cancelled between frames",
          final["state"] == "cancelled" and final["rendered"] < 50,
          str(final))

    # --- recovery ------------------------------------------------------
    recovery = client.recovery_status()
    check("recovery.status shape",
          isinstance(recovery["candidates"], list)
          and "incomplete_render_jobs" in recovery)
    try:
        client.recovery_restore(path=blend_path, force=True)
        check("recovery.restore refuses non-recovery path", False)
    except ipc.IPCRemoteError:
        check("recovery.restore refuses non-recovery path", True)
    bpy.ops.xsx.recovery_check()
    check("recovery panel summary",
          "recovery file" in bpy.context.window_manager.xsx
          .recovery_status)

    # --- token rotation kills old clients ------------------------------
    old_token = server.token
    bpy.ops.xsx.ipc_rotate_token()
    check("token rotated", desktop_ipc._server.token != old_token)
    stale = ipc.BlenderIPCClient(
        "127.0.0.1", desktop_ipc._server.port, old_token)
    try:
        stale.connect()
        check("old token dead after rotation", False)
    except ipc.IPCAuthError:
        check("old token dead after rotation", True)
    client.close()
    recovered_session = client.recover()
    check("client recovers via session file",
          bool(recovered_session) and client.ping()["pong"])
    client.close()

    # --- stop via operator ---------------------------------------------
    port = desktop_ipc._server.port
    bpy.ops.xsx.ipc_stop()
    check("server stopped", desktop_ipc._server is None)
    check("panel state stopped",
          not bpy.context.window_manager.xsx.ipc_running)
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2)
        check("port closed after stop", False)
    except OSError:
        check("port closed after stop", True)


if bpy is not None and __name__ == "__main__":
    main()
