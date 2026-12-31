"""Python code editor/runner inside Blender.

User scripts run with `bpy` and `xsx` in the namespace. `xsx` is the
pure-Python core package when it is importable (parallel work), else a
small namespace describing the add-on, so the runner works standalone.
Stdout/stderr and tracebacks are captured into scene properties and an
XSX_CODE_OUTPUT text block.
"""
import contextlib
import io
import traceback
import types

import bpy
from bpy.props import StringProperty
from bpy.types import Operator

TEMPLATE = '''# XSX Studio user script
# Available: bpy (Blender), xsx (core package if present, else addon info)
import bpy

print("XSX user script running, xsx =", xsx)
print("Scene:", bpy.context.scene.name,
      "objects:", len(bpy.context.scene.objects))
'''


def xsx_namespace():
    try:
        import xsx  # pure core, built in parallel; optional by design
        return xsx
    except Exception:
        return types.SimpleNamespace(
            name="xsx_studio addon (core package not importable)",
            version="0.1.0", standalone=True)


def ensure_code_text(name="XSX_UserScript.py"):
    text = bpy.data.texts.get(name)
    if text is None:
        text = bpy.data.texts.new(name)
        text.write(TEMPLATE)
    return text


def run_code_text(context, name):
    """Execute a text block; return (ok, captured_output)."""
    text = ensure_code_text(name)
    source = text.as_string()
    namespace = {"__name__": "__main__", "__file__": name,
                 "bpy": bpy, "xsx": xsx_namespace()}
    buffer = io.StringIO()
    ok = True
    try:
        code = compile(source, name, 'exec')
        with contextlib.redirect_stdout(buffer), \
                contextlib.redirect_stderr(buffer):
            exec(code, namespace)
    except Exception:
        ok = False
        buffer.write(traceback.format_exc())
    output = buffer.getvalue()
    props = context.scene.xsx
    props.code_text_name = name
    props.code_output = output[-4000:]
    props.code_status = "ok" if ok else "error (see XSX_CODE_OUTPUT)"
    out_text = bpy.data.texts.get("XSX_CODE_OUTPUT") or \
        bpy.data.texts.new("XSX_CODE_OUTPUT")
    out_text.clear()
    out_text.write(output)
    return ok, output


class XSX_OT_create_code_text(Operator):
    bl_idname = "xsx.create_code_text"
    bl_label = "Create / Open Code Text"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Text Name", default="XSX_UserScript.py")

    def execute(self, context):
        text = ensure_code_text(self.name)
        context.scene.xsx.code_text_name = text.name
        # Point any Text Editor area at the script.
        screen = getattr(context, "screen", None)
        if screen is not None:
            for area in screen.areas:
                if area.type == 'TEXT_EDITOR':
                    for space in area.spaces:
                        if space.type == 'TEXT_EDITOR':
                            space.text = text
        self.report({'INFO'}, "Code text %s ready" % text.name)
        return {'FINISHED'}


class XSX_OT_run_code(Operator):
    bl_idname = "xsx.run_code"
    bl_label = "Run Code"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Text Name (blank=scene)", default="")

    def execute(self, context):
        name = self.name or context.scene.xsx.code_text_name
        ok, output = run_code_text(context, name)
        first = output.strip().splitlines()[:1]
        self.report({'INFO'} if ok else {'ERROR'},
                    "Code %s: %s" % ("ok" if ok else "error",
                                     first[0] if first else "(no output)"))
        return {'FINISHED'} if ok else {'CANCELLED'}


CLASSES = (XSX_OT_create_code_text, XSX_OT_run_code)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
