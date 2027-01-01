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

from . import (animation_ops, camera_ops, code_runner, materials_lighting,
               mesh_authoring, operators, panels, properties, render_queue,
               rigging, simulation_ops, workspace)

_MODULES = (properties, workspace, mesh_authoring, rigging, animation_ops,
            camera_ops, materials_lighting, simulation_ops, code_runner,
            render_queue, operators, panels)


def register():
    for module in _MODULES:
        module.register()


def unregister():
    for module in reversed(_MODULES):
        module.unregister()


if __name__ == "__main__":
    register()
