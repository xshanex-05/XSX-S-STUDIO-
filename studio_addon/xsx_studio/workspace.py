"""XSX Studio workspace creation.

Blender workspaces/screens are created through operators that need a
window, so in a GUI session we duplicate a suitable factory workspace,
rename it and retarget its areas. In background/headless mode there may
be no window: then we retarget the areas of the existing screen when
possible and always record the intended layout in scene properties and
a text block, so the layout is explicit data instead of a fake claim.
"""
import json

import bpy
from bpy.types import Operator

# Desired area layout, in priority order. The first areas of the screen
# get the first types; extra areas keep their type.
DESIRED_AREAS = ("VIEW_3D", "DOPESHEET_EDITOR", "GRAPH_EDITOR",
                 "TEXT_EDITOR", "PROPERTIES", "OUTLINER", "NLA_EDITOR")
# DOPESHEET_EDITOR in timeline mode is Blender's Timeline.
AREA_LABELS = {
    "VIEW_3D": "Viewport", "DOPESHEET_EDITOR": "Timeline / Dope Sheet",
    "GRAPH_EDITOR": "Graph Editor", "TEXT_EDITOR": "Python Code",
    "PROPERTIES": "Properties", "OUTLINER": "Hierarchy / Outliner",
    "NLA_EDITOR": "Clip / Layer (NLA)",
}


def layout_record():
    return [{"type": t, "label": AREA_LABELS[t]} for t in DESIRED_AREAS]


def _configure_screen(screen):
    """Retarget existing areas; return list of resulting area types."""
    if screen is None:
        return []
    areas = list(screen.areas)
    for area, wanted in zip(areas, DESIRED_AREAS):
        try:
            area.type = wanted
        except Exception:
            pass
        # Timeline mode for the dope sheet area.
        if wanted == "DOPESHEET_EDITOR":
            for space in area.spaces:
                if space.type == 'DOPESHEET_EDITOR':
                    try:
                        space.mode = 'TIMELINE'
                    except Exception:
                        pass
    return [a.type for a in screen.areas]


def create_workspace(context, name="XSX Studio"):
    """Create/activate the XSX workspace. Returns a report dict."""
    report = {"name": name, "created": False, "activated": False,
              "area_types": [], "mode": "layout-record-only"}
    window = getattr(context, "window", None)
    workspace = bpy.data.workspaces.get(name)
    if workspace is None and window is not None:
        # Duplicate a factory workspace that already has timeline/code
        # areas when available, else duplicate the current one.
        base = (bpy.data.workspaces.get("Scripting")
                or bpy.data.workspaces.get("Animation")
                or window.workspace)
        try:
            window.workspace = base
            bpy.ops.workspace.duplicate()
            workspace = window.workspace
            workspace.name = name
            report["created"] = True
            report["mode"] = "gui-duplicate"
        except Exception as exc:  # headless / restricted context
            report["error"] = str(exc)
            workspace = None
    if workspace is not None and window is not None:
        try:
            window.workspace = workspace
            report["activated"] = True
        except Exception:
            pass
    screen = None
    screens = getattr(workspace, "screens", None) if workspace else None
    if screens:
        screen = screens[0]
    elif getattr(context, "screen", None) is not None:
        screen = context.screen
        if report["mode"] == "layout-record-only":
            report["mode"] = "headless-existing-screen"
    report["area_types"] = _configure_screen(screen)
    # Always persist the intended layout as inspectable data.
    scene = context.scene
    if hasattr(scene, "xsx"):
        scene.xsx.workspace_name = name
        scene.xsx.workspace_layout = json.dumps(layout_record())
    text = bpy.data.texts.get("XSX_WORKSPACE_LAYOUT.json") or \
        bpy.data.texts.new("XSX_WORKSPACE_LAYOUT.json")
    text.clear()
    text.write(json.dumps({"workspace": name, "areas": layout_record(),
                           "report": report}, indent=2))
    return report


class XSX_OT_create_workspace(Operator):
    bl_idname = "xsx.create_workspace"
    bl_label = "Create XSX Studio Workspace"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        report = create_workspace(context, context.scene.xsx.workspace_name)
        self.report({'INFO'}, "XSX workspace: %s areas=%s" % (
            report["mode"], ",".join(report["area_types"]) or "recorded"))
        return {'FINISHED'}


CLASSES = (XSX_OT_create_workspace,)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
