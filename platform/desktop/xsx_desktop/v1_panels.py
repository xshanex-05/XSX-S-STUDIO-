"""V1 desktop panels: visual node editor + bitmap draw workspace.

Both panels drive the real core engines (xsx.node_graph,
xsx.bitmap_editor); every control changes real data and Evaluate /
strokes produce real values/pixels.  Import is lazy-safe: if the
core is unavailable the panel shows the error instead of crashing
the whole application.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

BG = "#141824"
PANEL = "#1c2233"
ACCENT = "#2a3350"


def _btn(parent, text, cmd):
    return tk.Button(parent, text=text, command=cmd, bg=ACCENT,
                     fg="white", relief="flat", padx=8, pady=4)


class NodeEditorFrame(tk.Frame):
    """Create/connect/evaluate nodes on a canvas."""

    def __init__(self, master):
        super().__init__(master, bg=BG)
        self.status = tk.Label(self, text="", fg="#9fd8ff", bg=BG,
                               anchor="w")
        try:
            from xsx.node_graph import NodeGraph
            self.graph = NodeGraph("desktop")
            self.graph.add_node("animation.time", "time")
            self.graph.add_node("animation.ease", "ease")
            self.graph.add_node("animation.oscillate", "osc")
            self.graph.connect("time", "phase", "ease", "t")
            self.graph.connect("ease", "value", "osc", "time")
            self.pos = {"time": (30, 60), "ease": (200, 60),
                        "osc": (370, 60)}
            self._types = list(self.graph.registry.type_ids())
        except Exception as exc:  # core missing: honest error panel
            self.graph = None
            tk.Label(self, text="Node engine unavailable: %s" % exc,
                     fg="#ff9f9f", bg=BG).pack(anchor="w", padx=8)
            return
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.type_var = tk.StringVar(value=self._types[0])
        ttk.Combobox(bar, textvariable=self.type_var, state="readonly",
                     values=self._types, width=22).pack(side="left")
        _btn(bar, "Add node", self.add_node).pack(side="left", padx=4)
        _btn(bar, "Evaluate", self.evaluate).pack(side="left", padx=4)
        _btn(bar, "Connect selected→last", self.connect_last).pack(
            side="left", padx=4)
        self.canvas = tk.Canvas(self, bg="#0d1019", height=170,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.selected = None
        self._drag_node = None
        self.status.pack(fill="x", padx=8)
        self.redraw()

    def add_node(self):
        node = self.graph.add_node(self.type_var.get())
        n = len(self.pos)
        self.pos[node.node_id] = (30 + (n % 5) * 150, 30 + (n // 5) * 70)
        self.selected = node.node_id
        self.redraw()

    def connect_last(self):
        ids = list(self.pos)
        if not self.selected or len(ids) < 2:
            return
        target = [i for i in ids if i != self.selected][-1]
        src = self.graph.registry.get(
            self.graph._node(self.selected).type_id)
        dst = self.graph.registry.get(self.graph._node(target).type_id)
        for out in src.outputs:
            for inp in dst.inputs:
                try:
                    self.graph.connect(self.selected, out.name,
                                       target, inp.name)
                    self.status.config(
                        text="Connected %s.%s → %s.%s" % (
                            self.selected, out.name, target, inp.name))
                    self.redraw()
                    return
                except Exception:
                    continue
        self.status.config(text="No compatible free socket pair")

    def evaluate(self):
        try:
            result = self.graph.evaluate()
            vals = {nid: result.outputs.get(nid)
                    for nid in self.pos}
            self.status.config(text="Evaluated: %s" % (vals,))
        except Exception as exc:
            self.status.config(text="Evaluate failed: %s" % exc)

    def _press(self, event):
        for nid, (x, y) in self.pos.items():
            if x <= event.x <= x + 130 and y <= event.y <= y + 44:
                self.selected = nid
                self._drag_node = (nid, event.x - x, event.y - y)
                break
        self.redraw()

    def _drag(self, event):
        if self._drag_node:
            nid, dx, dy = self._drag_node
            self.pos[nid] = (event.x - dx, event.y - dy)
            self.redraw()

    def redraw(self):
        c = self.canvas
        c.delete("all")
        for conn in self.graph.connections:
            x1, y1 = self.pos.get(conn.from_node, (0, 0))
            x2, y2 = self.pos.get(conn.to_node, (0, 0))
            c.create_line(x1 + 130, y1 + 22, x2, y2 + 22,
                          fill="#9fd8ff", width=2)
        for nid, (x, y) in self.pos.items():
            node = self.graph._node(nid)
            fill = "#3a4670" if nid == self.selected else PANEL
            c.create_rectangle(x, y, x + 130, y + 44, fill=fill,
                               outline="#9fd8ff")
            c.create_text(x + 65, y + 14, text=nid, fill="white")
            c.create_text(x + 65, y + 32, text=node.type_id,
                          fill="#9fd8ff", font=("Segoe UI", 8))


class DrawFrame(tk.Frame):
    """Bitmap cel drawing: brush strokes produce real pixels."""

    def __init__(self, master):
        super().__init__(master, bg=BG)
        self.status = tk.Label(self, text="", fg="#9fd8ff", bg=BG,
                               anchor="w")
        try:
            from xsx.bitmap_editor import BitmapEditor
            self.editor = BitmapEditor(640, 360)
        except Exception as exc:
            self.editor = None
            tk.Label(self, text="Bitmap editor unavailable: %s" % exc,
                     fg="#ff9f9f", bg=BG).pack(anchor="w", padx=8)
            return
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.tool = tk.StringVar(value="brush")
        ttk.Combobox(bar, textvariable=self.tool, state="readonly",
                     values=["brush", "pencil", "eraser"],
                     width=10).pack(side="left")
        self.size = tk.IntVar(value=12)
        tk.Scale(bar, from_=1, to=60, orient="horizontal",
                 variable=self.size, bg=BG, fg="white",
                 highlightthickness=0, length=110).pack(side="left")
        _btn(bar, "Add layer", self._layer).pack(side="left", padx=4)
        _btn(bar, "Add cel", self._cel).pack(side="left", padx=4)
        _btn(bar, "Undo", self._undo).pack(side="left", padx=4)
        _btn(bar, "Redo", self._redo).pack(side="left", padx=4)
        self.canvas = tk.Canvas(self, bg="white", height=200,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._points = []
        self.canvas.bind("<Button-1>", self._start)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._end)
        self.status.pack(fill="x", padx=8)
        self._info()

    def _info(self):
        e = self.editor
        self.status.config(
            text="Cel %d/%d  layers %d  frames %d" % (
                e.active_cel_index + 1, len(e.cels),
                len(e.layers), e.total_frames))

    def _layer(self):
        self.editor.add_layer()
        self._info()

    def _cel(self):
        self.editor.add_cel(copy_layers_from=self.editor.active_cel_index)
        self._info()

    def _undo(self):
        self.editor.undo()
        self._info()

    def _redo(self):
        self.editor.redo()
        self._info()

    def _start(self, event):
        self._points = [(event.x, event.y)]

    def _move(self, event):
        if self._points:
            x0, y0 = self._points[-1]
            self.canvas.create_line(x0, y0, event.x, event.y,
                                    width=max(1, self.size.get() // 2),
                                    fill="black", capstyle="round")
        self._points.append((event.x, event.y))

    def _end(self, _event):
        if len(self._points) >= 1:
            w = max(1, self.canvas.winfo_width())
            h = max(1, self.canvas.winfo_height())
            pts = [(x / w * 640, y / h * 360) for x, y in self._points]
            self.editor.stroke(pts, tool=self.tool.get(),
                               size=float(self.size.get()),
                               color=(20, 20, 40, 255))
        self._points = []
        self._info()
