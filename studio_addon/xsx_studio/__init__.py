"""XSX Studio: a general-purpose animation studio workspace for Blender.

Style-independent by design: character animation, product/vehicle,
creature, mechanical, motion-graphics/2D and scene projects share the
same project/asset/hierarchy/timeline/rig/camera/material/code/render
tools. Art direction is a per-project choice, never a built-in lock.

Works standalone. If the pure-Python `xsx` core package is importable
it is exposed to the code runner; nothing here depends on it.
"""
bl_info = {
    "name": "XSX Studio",
    "author": "xshanex / XSX Studio",
    "version": (0, 1, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > XSX Studio",
    "description": "General-purpose animation studio workspace: projects, "
                   "assets, hierarchy, timeline/NLA, rigs, cameras, "
                   "materials, code runner and render queue",
    "category": "Animation",
}

import bpy  # noqa: E402

from . import (animation_ops, camera_ops, code_runner, desktop_ipc,
               materials_lighting, mesh_authoring, operators, panels,
               properties, render_queue, rigging, simulation_ops, workspace)

# desktop_ipc registers after operators/render_queue (it drives them)
# and before panels (the Desktop Link panel reads its status).
_MODULES = (properties, workspace, mesh_authoring, rigging, animation_ops,
            camera_ops, materials_lighting, simulation_ops, code_runner,
            render_queue, operators, desktop_ipc, panels)

_REGISTERED = False


def register():
    global _REGISTERED
    if _REGISTERED:
        return  # desktop launch expr + enabled add-on can both call this
    for module in _MODULES:
        module.register()
    _REGISTERED = True


def unregister():
    global _REGISTERED
    if not _REGISTERED:
        return
    for module in reversed(_MODULES):
        module.unregister()
    _REGISTERED = False


if __name__ == "__main__":
    register()
