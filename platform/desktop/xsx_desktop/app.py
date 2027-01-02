"""XSX Studio native desktop frontend (Tkinter, packaged for Windows).

Project home (nine templates + recent) and the editor: hierarchy,
viewport with click-select/drag for 2D elements, contextual editable
properties, graphical timeline and graph editor with draggable
keyframes, code editor, render queue.  All state changes go through
StudioController, so every GUI action is undoable and headless
tests cover the same code paths.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from .controller import (BRUSH_TOOLS, INTERPOLATIONS, SHAPE_KINDS,
                         TRACK_TYPES, StudioController, color_hex)

BG = "#141824"
PANEL = "#1c2233"
ACCENT = "#2a3350"
TEXT = "#e8eefc"
MUTED = "#9fd8ff"


def _hex(fill):
    return "#%02x%02x%02x" % tuple(
        int(max(0, min(1, c)) * 255) for c in fill)


class StudioApp(tk.Tk):
    def __init__(self, controller=None):
        super().__init__()
        self.title("XSX Studio")
        self.geometry("1400x900")
        self.configure(bg=BG)
        self.c = controller or StudioController()
        self.selected_key = None      # (motion, channel, time)
        self.cel_index = 0            # current cel in selected sequence
        self.onion_var = None
        self._drag = None             # viewport drag state
        self._stroke = None           # in-progress brush stroke
        self._pan_drag = None
        self._clip_drag = None        # timeline clip drag state
        self._view_custom = False     # user zoomed/panned
        self._cel_photos = {}         # PhotoImage cache (refs kept)
        self._wave_cache = {}
        self.brush_colour = "#111111"
        self.production_buttons = {}
        self._key_drag = None         # timeline/graph key drag state
        self._timeline_geom = {}
        self._graph_geom = {}
        self._prop_widgets = {}
        self.v1_panels = {}
        self._build()
        self.bind_all("<Control-z>", lambda _e: self.undo())
        self.bind_all("<Control-y>", lambda _e: self.redo())
        self.bind_all("<Control-s>", lambda _e: self.save())
        self.bind_all("<Control-Shift-S>", lambda _e: self.save_as())
        self.bind_all("<Control-o>", lambda _e: self.open())
        self.bind_all("<Delete>", self._on_delete_key)
        self.bind_all("<space>", self._on_space)
        self.bind_all("<Left>", lambda _e: self._step_frame(-1))
        self.bind_all("<Right>", lambda _e: self._step_frame(1))
        self.bind_all("<Home>", lambda _e: self.set_time(0))
        self.bind_all("<End>", lambda _e: self.c.project
                      and self.set_time(self.c.project.duration))
        self.show_home()

    def _on_space(self, event):
        if event.widget.winfo_class() in ("Entry", "Text",
                                          "TCombobox", "Listbox"):
            return
        if self.c.project:
            self.toggle()
            return "break"

    def _step_frame(self, frames):
        if not self.c.project:
            return
        step = frames / max(self.c.project.fps, 1)
        self.set_time(self.c.time + step)

    # ------------------------------------------------------------ build
    def _button(self, parent, text, command, **kwargs):
        return tk.Button(parent, text=text, command=command, bg=ACCENT,
                         fg="white", relief="flat", padx=10, pady=6,
                         activebackground="#3a4670", **kwargs)

    def _build(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, borderwidth=0)
        style.map("Treeview", background=[("selected", "#35507e")])
        bar = tk.Frame(self, bg=PANEL)
        bar.pack(fill="x")
        self.undo_btn = None
        for label, cmd in [("Home", self.show_home),
                           ("Open", self.open), ("Save", self.save),
                           ("Save As", self.save_as),
                           ("Undo", self.undo), ("Redo", self.redo),
                           ("Import Asset", self.import_asset),
                           ("Render", self.render),
                           ("Blender", self.blender)]:
            btn = self._button(bar, label, cmd)
            btn.pack(side="left", padx=3, pady=4)
            if label == "Undo":
                self.undo_btn = btn
            if label == "Redo":
                self.redo_btn = btn
        self.status = tk.Label(bar, text="", bg=PANEL, fg=MUTED)
        self.status.pack(side="right", padx=8)
        self.home = tk.Frame(self, bg=BG)
        self.editor = tk.Frame(self, bg=BG)
        self._build_home()
        self._build_editor()

    def _build_home(self):
        tk.Label(self.home, text="XSX Studio", font=("Segoe UI", 28, "bold"),
                 fg="white", bg=BG).pack(anchor="w", padx=24, pady=(20, 2))
        tk.Label(self.home, text="New project from a template, or reopen "
                 "a recent project. One studio: 2D, 3D and hybrid.",
                 fg=MUTED, bg=BG).pack(anchor="w", padx=24, pady=(0, 14))
        grid = tk.Frame(self.home, bg=BG)
        grid.pack(fill="x", padx=24)
        self.template_buttons = {}
        for index, template in enumerate(self.c.templates()):
            card = tk.Frame(grid, bg=PANEL, padx=12, pady=10)
            card.grid(row=index // 3, column=index % 3, sticky="nsew",
                      padx=6, pady=6)
            grid.columnconfigure(index % 3, weight=1)
            tk.Label(card, text=template["title"],
                     font=("Segoe UI", 13, "bold"), fg="white",
                     bg=PANEL).pack(anchor="w")
            tk.Label(card, text=f"{template['dimension']}  ·  "
                     f"{template['description']}", fg=MUTED, bg=PANEL,
                     wraplength=340, justify="left").pack(anchor="w",
                                                          pady=4)
            btn = self._button(
                card, "Create",
                lambda tid=template["id"]: self.open_template(tid))
            btn.pack(anchor="w", pady=(4, 0))
            self.template_buttons[template["id"]] = btn
        tk.Label(self.home, text="Recent projects", fg="white", bg=BG,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=24,
                                                     pady=(16, 4))
        self.recent_list = tk.Listbox(self.home, height=6, bg=PANEL,
                                      fg=TEXT, relief="flat")
        self.recent_list.pack(fill="x", padx=24)
        self.recent_list.bind("<Double-Button-1>", self._open_recent)
        row = tk.Frame(self.home, bg=BG)
        row.pack(anchor="w", padx=24, pady=10)
        self._button(row, "Open selected", self._open_recent).pack(
            side="left", padx=(0, 6))
        self._button(row, "Open project folder…", self.open).pack(
            side="left")

    def _build_editor(self):
        main = tk.PanedWindow(self.editor, orient="horizontal", bg=BG)
        main.pack(fill="both", expand=True)
        self.main = main
        left = tk.Frame(main, bg=PANEL, width=250)
        center = tk.Frame(main, bg=BG)
        right = tk.Frame(main, bg=PANEL, width=320)
        main.add(left)
        main.add(center)
        main.add(right)

        tk.Label(left, text="Hierarchy", fg="white", bg=PANEL).pack(
            anchor="w", padx=8, pady=6)
        self.tree = ttk.Treeview(left, show="tree")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        tools = tk.Frame(center, bg=PANEL)
        tools.pack(fill="x")
        tk.Label(tools, text="Add:", fg=MUTED, bg=PANEL).pack(side="left",
                                                              padx=6)
        for kind in SHAPE_KINDS:
            self._button(tools, kind.title(),
                         lambda k=kind: self.add_shape(k)).pack(
                side="left", padx=2, pady=4)
        for label, cmd in [("Duplicate", self.duplicate_element),
                           ("Delete", self.delete_element),
                           ("Layer ↑", lambda: self.move_layer(1)),
                           ("Layer ↓", lambda: self.move_layer(-1)),
                           ("Fill…", self.pick_fill)]:
            self._button(tools, label, cmd).pack(side="left", padx=2,
                                                 pady=4)

        cel_tools = tk.Frame(center, bg=PANEL)
        cel_tools.pack(fill="x")
        tk.Label(cel_tools, text="Cels:", fg=MUTED, bg=PANEL).pack(
            side="left", padx=6)
        for label, cmd in [("New Blank", self.new_cel_sequence),
                           ("Import Frames…", self.import_cel_frames),
                           ("Add Blank", self.add_blank_cel),
                           ("Duplicate", self.duplicate_cel),
                           ("Delete", self.delete_cel),
                           ("◀ Move", lambda: self.move_cel(-1)),
                           ("Move ▶", lambda: self.move_cel(1)),
                           ("Prev", lambda: self.step_cel(-1)),
                           ("Next", lambda: self.step_cel(1)),
                           ("Hold…", self.set_cel_hold),
                           ("Exposure…", self.set_cel_exposure)]:
            self._button(cel_tools, label, cmd).pack(side="left", padx=2,
                                                     pady=4)
        self.onion_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            cel_tools, text="Onion", variable=self.onion_var,
            bg=PANEL, fg=TEXT, activebackground=PANEL,
            selectcolor=ACCENT,
            command=lambda: (self.c.set_onion(
                enabled=self.onion_var.get()), self.draw())).pack(
                side="left", padx=4)
        self.cel_label = tk.Label(cel_tools, text="", fg=MUTED, bg=PANEL)
        self.cel_label.pack(side="left", padx=6)

        # Production draw tools: every control calls the controller.
        draw_tools = tk.Frame(center, bg=PANEL)
        draw_tools.pack(fill="x")
        tk.Label(draw_tools, text="Draw:", fg=MUTED, bg=PANEL).pack(
            side="left", padx=6)
        self.tool_var = tk.StringVar(value="select")
        tool_box = ttk.Combobox(
            draw_tools, textvariable=self.tool_var, state="readonly",
            width=9, values=["select", *BRUSH_TOOLS, "pan"])
        tool_box.pack(side="left", pady=4)
        tool_box.bind("<<ComboboxSelected>>",
                      lambda _e: self.set_tool(self.tool_var.get()))
        self.production_buttons["Tool"] = tool_box
        tk.Label(draw_tools, text="Size", fg=MUTED, bg=PANEL).pack(
            side="left", padx=(8, 2))
        self.brush_size = tk.Scale(
            draw_tools, from_=1, to=80, orient="horizontal", length=90,
            bg=PANEL, fg=TEXT, highlightthickness=0, showvalue=0,
            command=lambda v: self._brush_changed(size=float(v)))
        self.brush_size.set(12)
        self.brush_size.pack(side="left")
        tk.Label(draw_tools, text="Opacity", fg=MUTED, bg=PANEL).pack(
            side="left", padx=(8, 2))
        self.brush_opacity = tk.Scale(
            draw_tools, from_=5, to=100, orient="horizontal", length=80,
            bg=PANEL, fg=TEXT, highlightthickness=0, showvalue=0,
            command=lambda v: self._brush_changed(
                opacity=float(v) / 100))
        self.brush_opacity.set(100)
        self.brush_opacity.pack(side="left")
        self.colour_btn = self._button(draw_tools, "Colour",
                                       self.pick_brush_colour)
        self.colour_btn.pack(side="left", padx=3, pady=4)
        self.production_buttons["Colour"] = self.colour_btn
        for label, cmd in [("Add Layer", self.add_cel_layer),
                           ("Layer ↑", lambda: self.move_cel_layer(1)),
                           ("Layer ↓", lambda: self.move_cel_layer(-1)),
                           ("Show/Hide", self.toggle_layer_visible),
                           ("Lock", self.toggle_layer_lock),
                           ("BG…", self.set_cel_background),
                           ("Zoom +", lambda: self.zoom_view(1.25)),
                           ("Zoom −", lambda: self.zoom_view(0.8)),
                           ("Fit", self.fit_view),
                           ("PNG Seq…", self.export_png_sequence),
                           ("Video…", self.export_video)]:
            btn = self._button(draw_tools, label, cmd)
            btn.pack(side="left", padx=2, pady=4)
            self.production_buttons[label] = btn

        # Timeline / audio tools.
        tl_tools = tk.Frame(center, bg=PANEL)
        tl_tools.pack(fill="x")
        tk.Label(tl_tools, text="Timeline:", fg=MUTED, bg=PANEL).pack(
            side="left", padx=6)
        self.track_type_var = tk.StringVar(value="text")
        track_box = ttk.Combobox(
            tl_tools, textvariable=self.track_type_var,
            state="readonly", width=9, values=list(TRACK_TYPES))
        track_box.pack(side="left", pady=4)
        self.production_buttons["Track type"] = track_box
        for label, cmd in [("Add Track", self.add_timeline_track),
                           ("Visible", lambda:
                            self.toggle_track_flag("visible")),
                           ("Mute", lambda:
                            self.toggle_track_flag("muted")),
                           ("Lock", lambda:
                            self.toggle_track_flag("locked")),
                           ("Split Clip", self.split_selected_clip),
                           ("Duplicate Clip",
                            self.duplicate_selected_clip),
                           ("Trim Clip…", self.trim_selected_clip),
                           ("Delete Clip", self.delete_selected_clip),
                           ("Import WAV…", self.import_wav),
                           ("Mixdown…", self.mixdown)]:
            btn = self._button(tl_tools, label, cmd)
            btn.pack(side="left", padx=2, pady=4)
            self.production_buttons[label] = btn
        self.snap_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            tl_tools, text="Snap", variable=self.snap_var, bg=PANEL,
            fg=TEXT, activebackground=PANEL, selectcolor=ACCENT,
            command=lambda: self.c.set_snapping(
                enabled=self.snap_var.get())).pack(side="left", padx=4)
        self.track_label = tk.Label(tl_tools, text="", fg=MUTED,
                                    bg=PANEL)
        self.track_label.pack(side="left", padx=6)

        self.canvas = tk.Canvas(center, bg="#0d1019",
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._canvas_press)
        self.canvas.bind("<B1-Motion>", self._canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._canvas_release)
        self.canvas.bind("<Double-Button-1>", self._canvas_double)
        self.canvas.bind("<Configure>", lambda _e: self.draw())
        self.canvas.bind("<MouseWheel>", self._canvas_wheel)
        self.canvas.bind("<Button-4>", self._canvas_wheel)
        self.canvas.bind("<Button-5>", self._canvas_wheel)

        controls = tk.Frame(center, bg=BG)
        controls.pack(fill="x")
        self._button(controls, "Play/Pause", self.toggle).pack(side="left")
        self.scrub = tk.Scale(
            controls, from_=0, to=1000, orient="horizontal", bg=BG,
            fg=TEXT, highlightthickness=0, showvalue=0,
            command=lambda v: self.set_time(
                float(v) / 1000 * self.c.project.duration
                if self.c.project else 0))
        self.scrub.pack(side="left", fill="x", expand=True)
        self.time_label = tk.Label(controls, text="0.00s", fg="white",
                                   bg=BG)
        self.time_label.pack(side="right", padx=6)

        channel_row = tk.Frame(center, bg=PANEL)
        channel_row.pack(fill="x")
        tk.Label(channel_row, text="Channel:", fg=MUTED,
                 bg=PANEL).pack(side="left", padx=6)
        self.channel_var = tk.StringVar()
        self.channel_box = ttk.Combobox(channel_row,
                                        textvariable=self.channel_var,
                                        state="readonly", width=27)
        self.channel_box.pack(side="left", pady=4)
        self.channel_box.bind("<<ComboboxSelected>>",
                              lambda _e: self._refresh_graph())
        tk.Label(channel_row, text="Interp:", fg=MUTED,
                 bg=PANEL).pack(side="left", padx=6)
        self.interp_var = tk.StringVar(value="smooth")
        interp_box = ttk.Combobox(channel_row,
                                  textvariable=self.interp_var,
                                  state="readonly", width=13,
                                  values=list(INTERPOLATIONS))
        interp_box.pack(side="left", pady=4)
        interp_box.bind("<<ComboboxSelected>>", self._apply_interp)
        self._button(channel_row, "Add key",
                     self.add_key_at_playhead).pack(side="left", padx=4)
        self._button(channel_row, "Delete key",
                     self.delete_selected_key).pack(side="left", padx=4)

        tabs = ttk.Notebook(center)
        self.tabs = tabs
        tabs.pack(fill="both", expand=False)
        timeline_tab = tk.Frame(tabs, bg=BG)
        graph_tab = tk.Frame(tabs, bg=BG)
        code_tab = tk.Frame(tabs, bg=BG)
        tabs.add(timeline_tab, text="Timeline")
        tabs.add(graph_tab, text="Graph")
        tabs.add(code_tab, text="Code")
        # V1 production panels, all bound to the active project
        # through the controller.  A panel that fails to build is
        # reported in its tab, never silently dropped.
        from . import v1_panels as _v1
        for label, frame_class in [
                ("Nodes", _v1.NodeEditorFrame),
                ("Draw", _v1.DrawFrame),
                ("Timeline Pro", _v1.TimelineProFrame),
                ("Audio", _v1.AudioFrame),
                ("Comp", _v1.CompFrame),
                ("Assets", _v1.AssetsFrame),
                ("QC", _v1.QCFrame),
                ("Character", _v1.CharacterFrame),
                ("Sim", _v1.SimFrame)]:
            tab = tk.Frame(tabs, bg=BG)
            tabs.add(tab, text=label)
            try:
                panel = frame_class(tab, self.c,
                                    on_change=self.refresh)
                panel.pack(fill="both", expand=True)
                self.v1_panels[label] = panel
            except Exception as exc:
                tk.Label(tab, text=f"{label} panel failed to "
                         f"load: {exc}", fg="#ff9f9f",
                         bg=BG).pack(anchor="w", padx=8)
        tabs.bind("<<NotebookTabChanged>>",
                  lambda _e: self._refresh_active_panel())
        self.timeline = tk.Canvas(timeline_tab, bg="#0d1019", height=170,
                                  highlightthickness=0)
        self.timeline.pack(fill="both", expand=True)
        self.timeline.bind("<Button-1>", self._timeline_press)
        self.timeline.bind("<B1-Motion>", self._timeline_drag)
        self.timeline.bind("<ButtonRelease-1>", self._key_release)
        self.timeline.bind("<Double-Button-1>", self._timeline_double)
        self.timeline.bind("<Configure>", lambda _e: self.draw_timeline())
        self.graph = tk.Canvas(graph_tab, bg="#0d1019", height=170,
                               highlightthickness=0)
        self.graph.pack(fill="both", expand=True)
        self.graph.bind("<Button-1>", self._graph_press)
        self.graph.bind("<B1-Motion>", self._graph_drag)
        self.graph.bind("<ButtonRelease-1>", self._key_release)
        self.graph.bind("<Double-Button-1>", self._graph_double)
        self.graph.bind("<Configure>", lambda _e: self.draw_graph())
        tk.Label(code_tab, text="Python animation code "
                 "(project, xsx, controller available)", fg=MUTED,
                 bg=BG).pack(anchor="w", padx=8, pady=4)
        self.code = tk.Text(code_tab, height=8, bg="#0d1019",
                            fg="#b6ffb6")
        self.code.insert("1.0", "# project.duration = 4\n")
        self.code.pack(fill="both", expand=True)
        self._button(code_tab, "Run Code", self.run_code).pack(fill="x")

        tk.Label(right, text="Properties", fg="white", bg=PANEL,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=8,
                                                     pady=6)
        self.props_title = tk.Label(right, text="Nothing selected",
                                    fg=MUTED, bg=PANEL)
        self.props_title.pack(anchor="w", padx=8)
        self.props_frame = tk.Frame(right, bg=PANEL)
        self.props_frame.pack(fill="both", expand=True, padx=8, pady=6)
        self.jobs = tk.Label(right, text="Render queue: idle", fg="white",
                             bg=PANEL, wraplength=300, justify="left")
        self.jobs.pack(fill="x", padx=8, pady=6)

    # ------------------------------------------------------------- home
    def show_home(self):
        self.editor.pack_forget()
        self.home.pack(fill="both", expand=True)
        self.recent_list.delete(0, "end")
        for path in self.c.recent():
            self.recent_list.insert("end", path)
        deps = self.c.dependency_report()
        blender = "ready" if deps["blender"]["available"] else "not found"
        self.status.config(
            text=f"Python {deps['python']} · Pillow "
                 f"{deps['pillow'] or 'missing'} · Blender {blender}")

    def show_editor(self):
        self.home.pack_forget()
        self.editor.pack(fill="both", expand=True)
        self.refresh()
        self.update_idletasks()
        try:
            width = max(self.winfo_width(), 1200)
            self.main.sash_place(0, 240, 0)
            self.main.sash_place(1, width - 330, 0)
        except Exception:
            pass
        self.refresh()

    def open_template(self, template_id, name=None):
        if name is None:
            title = next(t["title"] for t in self.c.templates()
                         if t["id"] == template_id)
            name = simpledialog.askstring(
                "New Project", "Project name", initialvalue=title)
            if not name:
                return None
        self.c.new_project(name, template=template_id)
        self.selected_key = None
        self.show_editor()
        return self.c.project

    def _open_recent(self, _event=None):
        selection = self.recent_list.curselection()
        if selection:
            self._open_path(self.recent_list.get(selection[0]))

    def _open_path(self, path):
        try:
            self.c.open_project(path)
        except Exception as exc:
            messagebox.showerror("Open", str(exc))
            return
        self.selected_key = None
        self.show_editor()

    def _refresh_active_panel(self):
        try:
            label = self.tabs.tab(self.tabs.select(), "text")
        except Exception:
            return
        panel = self.v1_panels.get(label)
        if panel is not None and self.c.project:
            try:
                panel.refresh()
            except Exception as exc:
                panel.status.config(text=f"{label} refresh failed: "
                                    f"{exc}", fg="#ff9f9f")

    # ---------------------------------------------------------- refresh
    def refresh(self):
        if not self.c.project:
            return
        self.tree.delete(*self.tree.get_children())
        for kind, name in self.c.hierarchy():
            item = self.tree.insert("", "end", text=f"{kind}: {name}",
                                    values=(kind, name))
            if self.c.selected == (kind, name):
                self.tree.selection_set(item)
        channels = [f"{motion} / {channel}"
                    for motion, channel, _keys in self.c.channels()]
        self.channel_box.config(values=channels)
        if channels and self.channel_var.get() not in channels:
            self.channel_var.set(channels[0])
        self.refresh_properties()
        self._refresh_cel_label()
        self._refresh_track_label()
        self.draw()
        self.draw_timeline()
        self.draw_graph()
        deps = self.c.dependency_report()
        blender = "ready" if deps["blender"]["available"] else "not found"
        status = self.c.project_status()
        missing = status["missing_assets"] + \
            status["missing_library_assets"]
        self.title(f"XSX Studio — {self.c.project.name}"
                   f"{' *' if status['dirty'] else ''}")
        self.status.config(
            text=f"{self.c.project.name} · {self.c.project.dimension}"
                 f" · {'● unsaved changes' if status['dirty'] else 'saved'}"
                 f" · {status['path'] or 'no file yet'}"
                 + (f" · ⚠ missing assets: {', '.join(missing)}"
                    if missing else "")
                 + (f" · ⚠ errors: {'; '.join(status['errors'])}"
                    if status["errors"] else "")
                 + f" · Blender {blender}",
            fg="#ff9f9f" if (missing or status["errors"]) else MUTED)
        self._refresh_active_panel()
        self.undo_btn.config(state="normal" if self.c.can_undo
                             else "disabled")
        self.redo_btn.config(state="normal" if self.c.can_redo
                             else "disabled")

    def _guard(self, fn):
        try:
            result = fn()
        except Exception as exc:
            messagebox.showerror("XSX Studio", str(exc))
            self.refresh()
            return None
        self.refresh()
        return result

    # ------------------------------------------------------- properties
    def refresh_properties(self):
        for child in self.props_frame.winfo_children():
            child.destroy()
        self._prop_widgets = {}
        if not self.c.selected:
            self.props_title.config(text="Nothing selected")
            return
        kind, name = self.c.selected
        self.props_title.config(text=f"{kind}: {name}")
        for row, field in enumerate(self.c.property_fields()):
            tk.Label(self.props_frame, text=field["label"], fg=TEXT,
                     bg=PANEL).grid(row=row, column=0, sticky="w",
                                    pady=2)
            value = field["value"]
            if field["type"] == "vec3":
                value = ", ".join(str(v) for v in value)
            if field["type"] == "bool" and field["editable"]:
                var = tk.BooleanVar(value=bool(value))
                widget = tk.Checkbutton(
                    self.props_frame, variable=var, bg=PANEL,
                    activebackground=PANEL,
                    command=lambda f=field, v=var:
                    self.apply_property(f["key"], v.get()))
                widget.grid(row=row, column=1, sticky="w")
                self._prop_widgets[field["key"]] = var
                continue
            var = tk.StringVar(value=str(value))
            entry = tk.Entry(self.props_frame, textvariable=var, width=17,
                             bg="#111625", fg=TEXT, relief="flat",
                             state="normal" if field["editable"]
                             else "disabled")
            entry.grid(row=row, column=1, sticky="ew", pady=2)
            self.props_frame.columnconfigure(1, weight=1)
            self._prop_widgets[field["key"]] = var
            if field["editable"]:
                entry.bind("<Return>", lambda _e, f=field, v=var:
                           self.apply_property(f["key"], v.get()))
                entry.bind("<FocusOut>", lambda _e, f=field, v=var:
                           self.apply_property(f["key"], v.get(),
                                               quiet=True))
            if field["type"] == "color" and field["editable"]:
                swatch = tk.Button(
                    self.props_frame, text="  ",
                    bg=value if value else PANEL, relief="flat",
                    command=lambda f=field, v=var:
                    self._pick_color(f["key"], v))
                swatch.grid(row=row, column=2, padx=4)

    def apply_property(self, key, value, quiet=False):
        if not self.c.selected:
            return
        kind, name = self.c.selected
        current = {f["key"]: f["value"]
                   for f in self.c.property_fields()}
        # FocusOut fires after Return too; skip no-op writes so one
        # edit stays one undo step.
        if str(current.get(key)) == str(value):
            return
        try:
            self.c.set_property(kind, name, key, value)
        except Exception as exc:
            if not quiet:
                messagebox.showerror("Property", str(exc))
            self.refresh_properties()
            return
        self.draw()
        self.draw_timeline()
        self.draw_graph()

    def _pick_color(self, key, var):
        _rgb, chosen = colorchooser.askcolor(
            color=var.get() or "#3366e6", title="Choose colour")
        if chosen:
            var.set(chosen)
            self.apply_property(key, chosen)
            self.refresh_properties()

    # ---------------------------------------------------------- actions
    def undo(self):
        if self.c.undo():
            self.refresh()

    def redo(self):
        if self.c.redo():
            self.refresh()

    def add_shape(self, kind):
        self._guard(lambda: self.c.add_shape(kind))

    def _selected_element(self):
        if self.c.selected and self.c.selected[0] == "element2d":
            return self.c.selected[1]
        messagebox.showinfo("XSX Studio", "Select a 2D element first.")
        return None

    def duplicate_element(self):
        eid = self._selected_element()
        if eid:
            self._guard(lambda: self.c.duplicate_element(eid))

    def delete_element(self):
        eid = self._selected_element()
        if eid:
            self._guard(lambda: self.c.delete_element(eid))

    def move_layer(self, direction):
        eid = self._selected_element()
        if eid:
            self._guard(lambda: self.c.move_element_layer(eid, direction))

    def pick_fill(self):
        eid = self._selected_element()
        if not eid:
            return
        element = self.c.project.canvas.element(eid)
        from .controller import color_hex
        _rgb, chosen = colorchooser.askcolor(
            color=color_hex(element.fill) or "#3366e6", title="Fill")
        if chosen:
            self._guard(lambda: self.c.set_element_color(eid, fill=chosen))

    # ------------------------------------------------------------ cels
    def _cel_target(self):
        """Selected cel sequence id, else the first sequence."""
        sequences = self.c.cel_sequences()
        if not sequences:
            messagebox.showinfo(
                "XSX Studio", "No cel sequence yet. Use New Blank or "
                "Import Frames… first.")
            return None
        if self.c.selected and self.c.selected[0] == "cel":
            seq_id = self.c.selected[1]
        else:
            seq_id = sequences[0]["id"]
            self.c.select("cel", seq_id)
        count = next(s for s in sequences
                     if s["id"] == seq_id)["asset_ids"]
        self.cel_index = max(0, min(self.cel_index, len(count) - 1))
        return seq_id

    def _cel_summary(self, seq_id):
        return next(s for s in self.c.cel_sequences()
                    if s["id"] == seq_id)

    def new_cel_sequence(self):
        count = simpledialog.askinteger(
            "New cel sequence", "Blank cels:", initialvalue=8,
            minvalue=1, maxvalue=999)
        if count:
            self.cel_index = 0
            self._guard(lambda: self.c.create_cel_sequence(
                blank_count=count))

    def import_cel_frames(self):
        sources = filedialog.askopenfilenames(
            title="Import cel frames",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp"),
                       ("All files", "*.*")])
        if sources:
            self.cel_index = 0
            # Real image-sequence import (decodes + embeds bitmaps,
            # works before first save).
            self._guard(lambda: self.c.import_image_sequence(
                list(sources)))

    def add_blank_cel(self):
        seq_id = self._cel_target()
        if seq_id:
            self.cel_index += 1
            self._guard(lambda: self.c.add_cel(
                seq_id, blank=True, index=self.cel_index))

    def duplicate_cel(self):
        seq_id = self._cel_target()
        if seq_id:
            index = self.cel_index
            self.cel_index += 1
            # Own bitmap copy: drawing on it never edits the original.
            self._guard(lambda: self.c.duplicate_frame(seq_id, index))

    def delete_cel(self):
        seq_id = self._cel_target()
        if seq_id:
            index = self.cel_index
            self._guard(lambda: self.c.delete_cel(seq_id, index))

    def move_cel(self, direction):
        seq_id = self._cel_target()
        if not seq_id:
            return
        count = len(self._cel_summary(seq_id)["asset_ids"])
        target = max(0, min(count - 1, self.cel_index + direction))
        source, self.cel_index = self.cel_index, target
        self._guard(lambda: self.c.move_cel(seq_id, source, target))

    def step_cel(self, direction):
        seq_id = self._cel_target()
        if not seq_id:
            return
        summary = self._cel_summary(seq_id)
        self.cel_index = max(
            0, min(len(summary["asset_ids"]) - 1,
                   self.cel_index + direction))
        start = self.cel_index * summary["hold"] / summary["pose_fps"]
        self.c.set_time(min(start, self.c.project.duration))
        self.refresh()

    def set_cel_hold(self):
        seq_id = self._cel_target()
        if not seq_id:
            return
        hold = simpledialog.askinteger(
            "Cel hold", "Hold (pose frames per cel, 2 = on twos):",
            initialvalue=self._cel_summary(seq_id)["hold"],
            minvalue=1, maxvalue=99)
        if hold:
            self._guard(lambda: self.c.set_cel_hold(seq_id, hold))

    def set_cel_exposure(self):
        seq_id = self._cel_target()
        if not seq_id:
            return
        current = self.c.cel_exposure(seq_id, self.cel_index)["frames"]
        frames = simpledialog.askinteger(
            "Cel exposure", "Pose frames this cel is held:",
            initialvalue=current, minvalue=1, maxvalue=999)
        if frames:
            self._guard(lambda: self.c.set_cel_exposure(
                seq_id, self.cel_index, frames))

    # ------------------------------------------------- production draw
    def set_tool(self, tool):
        self.tool_var.set(tool)
        if tool in BRUSH_TOOLS:
            self.c.set_brush(tool=tool)
        self.status.config(text=f"Tool: {tool}")
        return tool

    def _brush_changed(self, size=None, opacity=None):
        try:
            self.c.set_brush(size=size, opacity=opacity)
        except Exception:
            pass

    def pick_brush_colour(self):
        _rgb, chosen = colorchooser.askcolor(
            color=self.brush_colour, title="Brush colour")
        if chosen:
            self.brush_colour = chosen
            self.c.set_brush(colour=chosen)
            self.colour_btn.config(bg=chosen)

    def _active_layer(self, seq_id):
        layers = self.c.cel_layers(seq_id, self.cel_index)["layers"]
        for layer in layers:
            if layer["id"] == self.c.active_layer_id:
                return layer
        return layers[-1] if layers else None

    def add_cel_layer(self):
        seq_id = self._cel_target()
        if seq_id:
            self._guard(lambda: self.c.add_cel_layer(
                seq_id, self.cel_index))

    def move_cel_layer(self, direction):
        seq_id = self._cel_target()
        if seq_id:
            layer = self._active_layer(seq_id)
            self._guard(lambda: self.c.move_cel_layer(
                seq_id, self.cel_index, layer["id"], direction))

    def toggle_layer_visible(self):
        seq_id = self._cel_target()
        if seq_id:
            layer = self._active_layer(seq_id)
            self._guard(lambda: self.c.set_cel_layer(
                seq_id, self.cel_index, layer["id"],
                visible=not layer["visible"]))

    def toggle_layer_lock(self):
        seq_id = self._cel_target()
        if seq_id:
            layer = self._active_layer(seq_id)
            self._guard(lambda: self.c.set_cel_layer(
                seq_id, self.cel_index, layer["id"],
                locked=not layer["locked"]))

    def set_cel_background(self):
        seq_id = self._cel_target()
        if not seq_id:
            return
        if messagebox.askyesno(
                "Cel background",
                "Transparent background?  (No = pick a colour)"):
            self._guard(lambda: self.c.set_cel_background(
                seq_id, self.cel_index, None))
            return
        _rgb, chosen = colorchooser.askcolor(title="Cel background")
        if chosen:
            self._guard(lambda: self.c.set_cel_background(
                seq_id, self.cel_index, chosen))

    def zoom_view(self, factor):
        self._view_custom = True
        self.c.zoom_view(factor, self.canvas.winfo_width() / 2,
                         self.canvas.winfo_height() / 2)
        self.draw()

    def fit_view(self):
        self._view_custom = False
        self.c.fit_view(max(self.canvas.winfo_width(), 600),
                        max(self.canvas.winfo_height(), 360))
        self.draw()

    def _canvas_wheel(self, event):
        factor = 1.1 if getattr(event, "delta", 0) > 0 \
            or getattr(event, "num", 0) == 4 else 0.9
        self._view_custom = True
        self.c.zoom_view(factor, event.x, event.y)
        self.draw()

    def export_png_sequence(self):
        seq_id = self._cel_target()
        if not seq_id:
            return
        outdir = filedialog.askdirectory(
            title="Export PNG sequence to folder")
        if outdir:
            files = self._guard(lambda: self.c.export_cel_png_sequence(
                seq_id, outdir))
            if files:
                self.status.config(
                    text=f"Exported {len(files)} PNG frames")

    def export_video(self):
        seq_id = self._cel_target()
        if not seq_id:
            return
        path = filedialog.asksaveasfilename(
            title="Export video", defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4")])
        if path:
            result = self._guard(lambda: self.c.export_cel_video(
                seq_id, path,
                include_audio=bool(self.c.audio_tracks())))
            if result:
                self.status.config(text=f"Video: {result['path']}")

    # ---------------------------------------------- timeline / audio
    def add_timeline_track(self):
        track = self._guard(lambda: self.c.add_timeline_track(
            self.track_type_var.get()))
        if track:
            self.c.selected_track = track["id"]
            self._refresh_track_label()

    def _selected_track_id(self):
        tracks = self.c.editor_tracks() if self.c.project else []
        if not tracks:
            messagebox.showinfo("XSX Studio", "No timeline tracks.")
            return None
        if self.c.selected_track in {t["id"] for t in tracks}:
            return self.c.selected_track
        self.c.selected_track = tracks[0]["id"]
        return tracks[0]["id"]

    def toggle_track_flag(self, flag):
        track_id = self._selected_track_id()
        if not track_id:
            return
        row = next(t for t in self.c.editor_tracks()
                   if t["id"] == track_id)
        self._guard(lambda: self.c.set_track_flags(
            track_id, **{flag: not row[flag]}))
        self._refresh_track_label()

    def _selected_clip_or_warn(self):
        if not self.c.selected_clip:
            messagebox.showinfo(
                "XSX Studio", "Select a clip in the timeline first.")
            return None
        return self.c.selected_clip

    def split_selected_clip(self):
        selected = self._selected_clip_or_warn()
        if selected:
            track_id, clip_id = selected
            self._guard(lambda: self.c.split_clip(
                track_id, clip_id, self.c.time))

    def duplicate_selected_clip(self):
        selected = self._selected_clip_or_warn()
        if selected:
            track_id, clip_id = selected
            self._guard(lambda: self.c.duplicate_clip(
                track_id, clip_id))

    def delete_selected_clip(self):
        selected = self._selected_clip_or_warn()
        if selected:
            track_id, clip_id = selected
            self._guard(lambda: self.c.delete_clip(track_id, clip_id))

    def trim_selected_clip(self):
        selected = self._selected_clip_or_warn()
        if not selected:
            return
        track_id, clip_id = selected
        row = next(t for t in self.c.editor_tracks()
                   if t["id"] == track_id)
        clip = next(c for c in row["clips"] if c["id"] == clip_id)
        duration = simpledialog.askfloat(
            "Trim clip", "Duration (s):",
            initialvalue=clip["duration"] or 1.0, minvalue=0.01)
        if duration:
            self._guard(lambda: self.c.trim_clip(
                track_id, clip_id, duration=duration))

    def import_wav(self):
        path = filedialog.askopenfilename(
            title="Import WAV audio",
            filetypes=[("WAV audio", "*.wav"), ("All files", "*.*")])
        if path:
            clip = self._guard(lambda: self.c.import_audio(
                path, start=self.c.time))
            if clip:
                self.status.config(text=f"Audio clip {clip.id} added")

    def mixdown(self):
        path = filedialog.asksaveasfilename(
            title="Mixdown WAV", defaultextension=".wav",
            filetypes=[("WAV audio", "*.wav")])
        if path:
            result = self._guard(lambda: self.c.mixdown_audio(path))
            if result:
                self.status.config(
                    text=f"Mixdown {result['duration']:.2f}s, "
                         f"{result['clips']} clips")

    def _refresh_track_label(self):
        if not hasattr(self, "track_label"):
            return
        if not self.c.project or not self.c.selected_track:
            self.track_label.config(text="")
            return
        row = next((t for t in self.c.editor_tracks()
                    if t["id"] == self.c.selected_track), None)
        if row:
            flags = "".join(
                letter for letter, key in
                (("V", "visible"), ("M", "muted"), ("L", "locked"))
                if row[key])
            self.track_label.config(
                text=f"{row['id']} [{flags}] "
                     f"{len(row['clips'])} clips")

    def _refresh_cel_label(self):
        if not hasattr(self, "cel_label"):
            return
        sequences = self.c.cel_sequences() if self.c.project else []
        if not sequences:
            self.cel_label.config(text="")
            return
        seq_id = self.c.selected[1] if self.c.selected and \
            self.c.selected[0] == "cel" else sequences[0]["id"]
        summary = next((s for s in sequences if s["id"] == seq_id),
                       sequences[0])
        self.cel_index = max(
            0, min(self.cel_index, len(summary["asset_ids"]) - 1))
        layer = self._active_layer(summary["id"])
        self.cel_label.config(
            text=f"{summary['id']} cel {self.cel_index + 1}/"
                 f"{len(summary['asset_ids'])} "
                 f"{summary['asset_ids'][self.cel_index]} "
                 f"hold {summary['hold']} @ {summary['pose_fps']:g}fps"
                 + (f" · {layer['name']}" if layer else ""))

    def on_select(self, _event):
        selection = self.tree.selection()
        if selection:
            kind, name = self.tree.item(selection[0], "values")
            try:
                self.c.select(kind, name)
            except Exception as exc:
                messagebox.showerror("Select", str(exc))
                return
            self.refresh_properties()
            self.draw()

    # --------------------------------------------------------- viewport
    def _viewport_rect(self):
        """Canvas rect on screen via the controller ViewTransform
        (fit letterbox, or the user's zoom/pan)."""
        w = max(self.canvas.winfo_width(), 600)
        h = max(self.canvas.winfo_height(), 360)
        canvas = self.c.project.canvas if self.c.project else None
        self.c.view.canvas_width = float(
            canvas.width if canvas else 1920)
        self.c.view.canvas_height = float(
            canvas.height if canvas else 1080)
        if self._view_custom:
            self.c.view.view_width = float(w)
            self.c.view.view_height = float(h)
        else:
            self.c.fit_view(w, h)
        return self.c.view.rect

    def _cel_photo(self, item, width, height):
        """PhotoImage of the real composited bitmap cel (with onion
        ghosts when enabled), or None for placeholder cels."""
        try:
            asset = self.c.project.asset(item["asset_id"])
        except Exception:
            return None
        if not (asset.metadata or {}).get("cel_editor"):
            return None
        onion = bool(self.onion_var and self.onion_var.get())
        info = self.c.cel_layers(item["id"], item["cel_index"])
        key = (item["asset_id"], item["cel_index"], width, height,
               onion, info["background"],
               tuple((layer["id"], layer["visible"], layer["opacity"],
                      layer["strokes"]) for layer in info["layers"]))
        if key not in self._cel_photos:
            try:
                from PIL import ImageTk
                image = self.c.composite_cel(
                    item["id"], item["cel_index"], onion=onion)
                image = image.resize((max(1, width), max(1, height)))
                self._cel_photos = {key: ImageTk.PhotoImage(image)}
            except Exception:
                return None
        return self._cel_photos[key]

    def draw(self):
        if not self.c.project:
            return
        cv = self.canvas
        cv.delete("all")
        ox, oy, w, h = self._viewport_rect()
        self._view_geom = (ox, oy, w, h)
        cv.create_rectangle(ox, oy, ox + w, oy + h, outline="#2a3350")
        cv.create_text(16, 14, anchor="nw", fill="white",
                       text=f"{self.c.project.name}  t={self.c.time:.2f}s",
                       font=("Segoe UI", 14, "bold"))

        def X(v):
            return ox + v * w

        def Y(v):
            return oy + v * h

        for it in self.c.viewport_items(
                onion_skin=bool(self.onion_var and self.onion_var.get())):
            fill = _hex(it["fill"])
            outline = _hex(it["stroke"]) if it.get("stroke") else ""
            width = max(1, int(it.get("stroke_width") or 1))
            if it["kind"] in ("cel", "cel_onion"):
                photo = self._cel_photo(
                    it, round(it["w"] * w), round(it["h"] * h)) \
                    if it["kind"] == "cel" else None
                if photo is not None:
                    cv.create_image(X(it["x"]), Y(it["y"]),
                                    anchor="nw", image=photo)
                    if self.c.selected == ("cel", it["id"]):
                        cv.create_rectangle(
                            X(it["x"]) - 3, Y(it["y"]) - 3,
                            X(it["x"] + it["w"]) + 3,
                            Y(it["y"] + it["h"]) + 3,
                            outline="#ffd166", width=2, dash=(5, 3))
                    continue
                if it["kind"] == "cel_onion":
                    try:
                        ghost = self.c.project.asset(it["asset_id"])
                        if (ghost.metadata or {}).get("cel_editor"):
                            continue  # in current composite already
                    except Exception:
                        pass
            if it["kind"] == "bone":
                (x1, y1), (x2, y2) = it["points"]
                cv.create_line(X(x1), Y(y1), X(x2), Y(y2),
                               fill=fill, width=3)
            elif it["kind"] in ("polygon", "line") and it["points"]:
                coords = [v for x, y in it["points"]
                          for v in (X(x), Y(y))]
                if it["kind"] == "polygon":
                    cv.create_polygon(coords, fill=fill, outline=outline)
                else:
                    cv.create_line(coords, fill=fill, width=width + 2)
            elif it["kind"] in ("circle", "ellipse"):
                cv.create_oval(X(it["x"]), Y(it["y"]),
                               X(it["x"] + it["w"]), Y(it["y"] + it["h"]),
                               fill=fill, outline=outline, width=width)
            elif it["kind"] in ("rect", "node", "cel", "cel_onion"):
                # Cel frames are labelled frames (asset id text
                # below); onion ghosts are dashed, never solid.
                cv.create_rectangle(
                    X(it["x"]), Y(it["y"]), X(it["x"] + it["w"]),
                    Y(it["y"] + it["h"]),
                    fill="" if it["kind"] in ("cel", "cel_onion")
                    else fill,
                    outline=outline or fill, width=width,
                    dash=(6, 4) if it["kind"] == "cel_onion" else ())
            if it.get("text"):
                size = max(9, int(it.get("font", 0.03) * h))
                cv.create_text(X(it["x"]), Y(it["y"]), anchor="nw",
                               fill=fill, text=it["text"],
                               font=("Segoe UI", size, "bold"))
            if self.c.selected in (("element2d", it["id"]),
                                   ("cel", it["id"])) \
                    and it["kind"] != "cel_onion":
                cv.create_rectangle(
                    X(it["x"]) - 3, Y(it["y"]) - 3,
                    X(it["x"] + it["w"]) + 3, Y(it["y"] + it["h"]) + 3,
                    outline="#ffd166", width=2, dash=(5, 3))
        self.time_label.config(text=f"{self.c.time:.2f}s")

    def _stroke_point(self, event, seq_id):
        """Screen point -> bitmap pixel of the current cel."""
        ox, oy, w, h = self._viewport_rect()
        canvas = self.c.project.canvas
        seq = next(s for s in canvas.cels if s.id == seq_id)
        info = self.c.cel_layers(seq_id, self.cel_index)
        canvas_x = (event.x - ox) / w * canvas.width
        canvas_y = (event.y - oy) / h * canvas.height
        return ((canvas_x - seq.x) / seq.width * info["width"],
                (canvas_y - seq.y) / seq.height * info["height"])

    def _canvas_press(self, event):
        if not self.c.project or not self.c.project.canvas:
            return
        tool = self.tool_var.get()
        if tool == "pan":
            self._view_custom = True
            self._pan_drag = (event.x, event.y)
            return
        if tool in BRUSH_TOOLS:
            seq_id = self._cel_target()
            if not seq_id:
                return
            self.c.set_brush(tool=tool, size=self.brush_size.get(),
                             opacity=self.brush_opacity.get() / 100,
                             colour=self.brush_colour)
            point = self._stroke_point(event, seq_id)
            self._stroke = {"seq": seq_id, "points": [point],
                            "screen": [(event.x, event.y)]}
            return
        ox, oy, w, h = self._viewport_rect()
        eid = self.c.element_at((event.x - ox) / w, (event.y - oy) / h)
        if eid:
            self.c.select("element2d", eid)
            element = self.c.project.canvas.element(eid)
            self.c.begin_transaction(f"Move {eid}")
            self._drag = {"id": eid, "start": (event.x, event.y),
                          "origin": (element.x, element.y),
                          "w": w, "h": h}
            self.refresh_properties()
            self.draw()
        else:
            self.c.selected = None
            self.refresh_properties()
            self.draw()

    def _canvas_drag(self, event):
        if self._pan_drag:
            self.c.pan_view(event.x - self._pan_drag[0],
                            event.y - self._pan_drag[1])
            self._pan_drag = (event.x, event.y)
            self.draw()
            return
        if self._stroke:
            self._stroke["points"].append(
                self._stroke_point(event, self._stroke["seq"]))
            last = self._stroke["screen"][-1]
            self._stroke["screen"].append((event.x, event.y))
            self.canvas.create_line(
                last[0], last[1], event.x, event.y,
                fill=self.brush_colour
                if self.tool_var.get() != "eraser" else "#ff5d73",
                width=max(1, int(self.brush_size.get()
                                 * self.c.view.scale)), capstyle="round")
            return
        if not self._drag:
            return
        canvas = self.c.project.canvas
        dx = (event.x - self._drag["start"][0]) / self._drag["w"] \
            * canvas.width
        dy = (event.y - self._drag["start"][1]) / self._drag["h"] \
            * canvas.height
        try:
            self.c.move_element(self._drag["id"],
                                self._drag["origin"][0] + dx,
                                self._drag["origin"][1] + dy)
        except Exception:
            return
        self.draw()

    def _canvas_release(self, _event):
        if self._pan_drag:
            self._pan_drag = None
            return
        if self._stroke:
            stroke, self._stroke = self._stroke, None
            self._cel_photos = {}
            self._guard(lambda: self.c.apply_stroke(
                stroke["seq"], self.cel_index, stroke["points"]))
            return
        if self._drag:
            self._drag = None
            self.c.end_transaction()
            self.refresh()

    def _canvas_double(self, event):
        if not self.c.project or not self.c.project.canvas:
            return
        ox, oy, w, h = self._viewport_rect()
        eid = self.c.element_at((event.x - ox) / w, (event.y - oy) / h)
        if not eid:
            return
        element = self.c.project.canvas.element(eid)
        if element.kind == "text":
            text = simpledialog.askstring("Edit text", "Text",
                                          initialvalue=element.text)
            if text:
                self._guard(lambda: self.c.set_element_text(eid, text))

    # --------------------------------------------------------- timeline
    _LABEL_W = 170
    _ROW_H = 22

    def _time_x(self, t, geom):
        return geom["x0"] + (t / geom["duration"]) * geom["width"] \
            if geom["duration"] else geom["x0"]

    def _x_time(self, x, geom):
        if not geom["width"]:
            return 0.0
        t = (x - geom["x0"]) / geom["width"] * geom["duration"]
        return max(0.0, min(geom["duration"], t))

    def draw_timeline(self):
        if not self.c.project:
            return
        cv = self.timeline
        cv.delete("all")
        w = max(cv.winfo_width(), 600)
        rows = self.c.timeline_rows()
        duration = max(rows["duration"], 0.001)
        geom = {"x0": self._LABEL_W, "width": w - self._LABEL_W - 16,
                "duration": duration, "rows": []}
        self._timeline_geom = geom
        # ruler
        step = 1.0 if duration <= 10 else 5.0
        t = 0.0
        while t <= duration + 1e-9:
            x = self._time_x(t, geom)
            cv.create_line(x, 18, x, 24, fill=MUTED)
            cv.create_text(x, 4, anchor="n", fill=MUTED,
                           text=f"{t:g}s", font=("Segoe UI", 8))
            t += step
        y = 28
        for layer in rows["layers"]:
            cv.create_text(8, y + 4, anchor="nw", fill="white",
                           text=f"▸ {layer['name']}",
                           font=("Segoe UI", 9, "bold"))
            for placement in layer["placements"]:
                x1 = self._time_x(placement["start"], geom)
                x2 = self._time_x(min(placement["end"], duration), geom)
                cv.create_rectangle(x1, y + 2, max(x2, x1 + 4),
                                    y + self._ROW_H - 4, fill=ACCENT,
                                    outline=MUTED)
                cv.create_text(x1 + 4, y + 4, anchor="nw", fill="white",
                               text=placement["motion"],
                               font=("Segoe UI", 8))
            geom["rows"].append({"y": y, "kind": "layer"})
            y += self._ROW_H
        for track in rows["tracks"]:
            label = f"{track['motion']} / {track['channel']}"
            cv.create_text(8, y + 4, anchor="nw", fill=TEXT, text=label,
                           font=("Segoe UI", 8))
            cv.create_line(geom["x0"], y + self._ROW_H // 2,
                           geom["x0"] + geom["width"],
                           y + self._ROW_H // 2, fill="#2a3350")
            for ktime, _value, _interp in track["keys"]:
                x = self._time_x(ktime, geom)
                cy = y + self._ROW_H // 2
                selected = self.selected_key == (
                    track["motion"], track["channel"], ktime)
                cv.create_polygon(
                    x, cy - 7, x + 7, cy, x, cy + 7, x - 7, cy,
                    fill="#ffd166" if selected else "#9fd8ff",
                    outline="white" if selected else "")
            geom["rows"].append({"y": y, "kind": "track",
                                 "motion": track["motion"],
                                 "channel": track["channel"]})
            y += self._ROW_H
        # Unified editor tracks: cel/audio/image/video/text/effect
        # (motion layers already drawn above as placements).
        for track in rows.get("editor_tracks", []):
            if track["type"] == "motion":
                continue
            flags = "".join(
                letter for letter, key in
                (("V", "visible"), ("M", "muted"), ("L", "locked"))
                if track[key])
            cv.create_text(
                8, y + 4, anchor="nw",
                fill="#ffd166" if self.c.selected_track == track["id"]
                else TEXT,
                text=f"{track['type']}: {track['name']} [{flags}]",
                font=("Segoe UI", 8))
            clip_geoms = []
            for clip in track["clips"]:
                end = clip["end"] if clip["end"] is not None \
                    else duration
                x1 = self._time_x(clip["start"], geom)
                x2 = self._time_x(min(end, duration), geom)
                selected = self.c.selected_clip == (track["id"],
                                                    clip["id"])
                cv.create_rectangle(
                    x1, y + 2, max(x2, x1 + 4), y + self._ROW_H - 4,
                    fill="#35507e" if selected else ACCENT,
                    outline="#ffd166" if selected else MUTED)
                if track["type"] == "audio":
                    self._draw_waveform(cv, track, clip, x1,
                                        max(x2, x1 + 4), y)
                cv.create_text(x1 + 4, y + 4, anchor="nw", fill="white",
                               text=str(clip["label"]),
                               font=("Segoe UI", 8))
                clip_geoms.append({"id": clip["id"], "x1": x1,
                                   "x2": max(x2, x1 + 4),
                                   "start": clip["start"]})
            geom["rows"].append({"y": y, "kind": "editor",
                                 "track_id": track["id"],
                                 "clips": clip_geoms})
            y += self._ROW_H
        geom["height"] = y
        playhead = self._time_x(self.c.time, geom)
        cv.create_line(playhead, 20, playhead, max(y, 60),
                       fill="#ff5d73", width=2)

    def _draw_waveform(self, cv, track, clip, x1, x2, y):
        """Real peaks from controller.waveform inside the clip."""
        buckets = max(8, int(x2 - x1) // 3)
        key = (track["id"], clip["id"], clip["source_in"],
               clip["duration"], buckets)
        if key not in self._wave_cache:
            try:
                data = self.c.waveform(track_id=track["name"],
                                       clip_id=clip["id"],
                                       buckets=buckets)
                self._wave_cache = {key: data["peaks"]}
            except Exception:
                self._wave_cache = {key: []}
        peaks = self._wave_cache[key]
        mid = y + self._ROW_H / 2
        amp = self._ROW_H / 2 - 3
        for i, (low, high) in enumerate(peaks):
            x = x1 + (x2 - x1) * i / max(len(peaks), 1)
            cv.create_line(x, mid - high * amp, x, mid - low * amp,
                           fill="#7ee2a8")

    def _timeline_row(self, event):
        for row in self._timeline_geom.get("rows", []):
            if row["y"] <= event.y < row["y"] + self._ROW_H:
                return row
        return None

    def _nearest_key(self, motion, channel, t, tolerance=0.08):
        keys = [k for m, ch, ks in self.c.channels()
                if m == motion and ch == channel for k in ks]
        if not keys:
            return None
        nearest = min(keys, key=lambda k: abs(k.time - t))
        span = max(self.c.project.duration, 0.001)
        return nearest if abs(nearest.time - t) <= tolerance * span \
            else None

    def _timeline_press(self, event):
        if not self.c.project:
            return
        geom = self._timeline_geom
        t = self._x_time(event.x, geom)
        row = self._timeline_row(event)
        if row and row["kind"] == "editor":
            self.c.selected_track = row["track_id"]
            self._refresh_track_label()
            for clip in row["clips"]:
                if clip["x1"] <= event.x <= clip["x2"]:
                    self.c.select_clip(row["track_id"], clip["id"])
                    self.c.begin_transaction("Move clip")
                    self._clip_drag = {
                        "track_id": row["track_id"],
                        "clip_id": clip["id"],
                        "grab_offset": t - clip["start"]}
                    self.draw_timeline()
                    return
            self.set_time(self.c.snap_time(t)
                          if self.snap_var.get() else t)
            return
        if row and row["kind"] == "track":
            self.channel_var.set(f"{row['motion']} / {row['channel']}")
            key = self._nearest_key(row["motion"], row["channel"], t)
            if key is not None:
                self.selected_key = (row["motion"], row["channel"],
                                     key.time)
                self.interp_var.set(key.interp
                                    if key.interp in INTERPOLATIONS
                                    else "smooth")
                self.c.begin_transaction("Move key")
                self._key_drag = {"mode": "timeline"}
                self.draw_timeline()
                self.draw_graph()
                return
        self.set_time(t)

    def _timeline_drag(self, event):
        if self._clip_drag:
            t = self._x_time(event.x, self._timeline_geom)
            start = max(0.0, t - self._clip_drag["grab_offset"])
            try:
                self.c.move_clip(self._clip_drag["track_id"],
                                 self._clip_drag["clip_id"], start,
                                 snap=self.snap_var.get())
            except Exception:
                return
            self.draw_timeline()
            self.draw()
            return
        if not self._key_drag or not self.selected_key:
            return
        motion, channel, old_time = self.selected_key
        new_time = round(self._x_time(event.x, self._timeline_geom), 3)
        if new_time == old_time:
            return
        try:
            self.c.move_keyframe(motion, channel, old_time, new_time)
        except Exception:
            return
        self.selected_key = (motion, channel, new_time)
        self.draw_timeline()
        self.draw_graph()
        self.draw()

    def _timeline_double(self, event):
        row = self._timeline_row(event)
        if not row or row["kind"] != "track":
            return
        t = round(self._x_time(event.x, self._timeline_geom), 3)
        self._add_key(row["motion"], row["channel"], t)

    def _add_key(self, motion, channel, t):
        try:
            curve = self.c.channel_curve(motion, channel, samples=2)
            value = self.c.project.motions_by_name[motion] \
                .sample(t).get(channel, 0.0)
            if isinstance(value, tuple):
                raise ValueError("tuple channel cannot be keyed here")
            self.c.add_keyframe(motion, channel, t, float(value),
                                self.interp_var.get())
        except Exception as exc:
            messagebox.showerror("Add key", str(exc))
            return
        self.selected_key = (motion, channel, t)
        self.refresh()

    # ------------------------------------------------------------ graph
    def _current_channel(self):
        text = self.channel_var.get()
        if " / " in text:
            motion, channel = text.split(" / ", 1)
            return motion, channel
        channels = self.c.channels()
        if channels:
            return channels[0][0], channels[0][1]
        return None

    def _refresh_graph(self):
        self.draw_graph()
        self.draw_timeline()

    def draw_graph(self):
        if not self.c.project:
            return
        cv = self.graph
        cv.delete("all")
        current = self._current_channel()
        if not current:
            cv.create_text(16, 16, anchor="nw", fill=MUTED,
                           text="No animation channels yet. Add a key "
                                "from the Timeline tab.")
            return
        motion, channel = current
        try:
            curve = self.c.channel_curve(motion, channel)
        except Exception as exc:
            cv.create_text(16, 16, anchor="nw", fill="#ff5d73",
                           text=str(exc))
            return
        w = max(cv.winfo_width(), 600)
        h = max(cv.winfo_height(), 150)
        values = [v for _t, v in curve["points"]] + \
            [v for _t, v, _i in curve["keys"]]
        lo, hi = min(values), max(values)
        pad = (hi - lo) * 0.15 or 1.0
        lo, hi = lo - pad, hi + pad
        geom = {"x0": 56, "width": w - 76, "y0": 14, "height": h - 40,
                "duration": max(curve["duration"], 0.001),
                "lo": lo, "hi": hi, "motion": motion, "channel": channel}
        self._graph_geom = geom

        def gx(t):
            return geom["x0"] + t / geom["duration"] * geom["width"]

        def gy(v):
            return geom["y0"] + (hi - v) / (hi - lo) * geom["height"]

        geom["gx"], geom["gy"] = gx, gy
        cv.create_text(8, 8, anchor="nw", fill="white",
                       text=f"{motion} / {channel}",
                       font=("Segoe UI", 10, "bold"))
        cv.create_text(8, gy(hi - pad), anchor="nw", fill=MUTED,
                       text=f"{hi - pad:.3g}", font=("Segoe UI", 8))
        cv.create_text(8, gy(lo + pad) - 12, anchor="nw", fill=MUTED,
                       text=f"{lo + pad:.3g}", font=("Segoe UI", 8))
        if lo < 0 < hi:
            cv.create_line(geom["x0"], gy(0), geom["x0"] + geom["width"],
                           gy(0), fill="#2a3350")
        coords = [coord for t, v in curve["points"]
                  for coord in (gx(t), gy(v))]
        if len(coords) >= 4:
            cv.create_line(coords, fill="#9fd8ff", width=2, smooth=True)
        for ktime, value, interp in curve["keys"]:
            selected = self.selected_key == (motion, channel, ktime)
            r = 7 if selected else 5
            cv.create_oval(gx(ktime) - r, gy(value) - r,
                           gx(ktime) + r, gy(value) + r,
                           fill="#ffd166" if selected else "white",
                           outline="#141824")
            if selected:
                cv.create_text(gx(ktime) + 10, gy(value) - 10,
                               anchor="sw", fill="#ffd166",
                               text=f"{ktime:.2f}s  {value:.3g}  {interp}",
                               font=("Segoe UI", 9))
        playhead = gx(min(self.c.time, geom["duration"]))
        cv.create_line(playhead, geom["y0"], playhead,
                       geom["y0"] + geom["height"], fill="#ff5d73",
                       width=1)

    def _graph_values(self, event):
        geom = self._graph_geom
        t = (event.x - geom["x0"]) / geom["width"] * geom["duration"]
        t = max(0.0, min(geom["duration"], t))
        value = geom["hi"] - (event.y - geom["y0"]) / geom["height"] \
            * (geom["hi"] - geom["lo"])
        return round(t, 3), value

    def _graph_press(self, event):
        geom = self._graph_geom
        if not geom or "gx" not in geom:
            return
        t, _value = self._graph_values(event)
        key = self._nearest_key(geom["motion"], geom["channel"], t)
        if key is not None:
            self.selected_key = (geom["motion"], geom["channel"], key.time)
            self.interp_var.set(key.interp if key.interp in INTERPOLATIONS
                                else "smooth")
            self.c.begin_transaction("Move key")
            self._key_drag = {"mode": "graph"}
            self.draw_graph()
            self.draw_timeline()
        else:
            self.set_time(t)

    def _graph_drag(self, event):
        if not self._key_drag or not self.selected_key:
            return
        motion, channel, old_time = self.selected_key
        new_time, value = self._graph_values(event)
        try:
            if new_time != old_time:
                self.c.move_keyframe(motion, channel, old_time, new_time,
                                     value=value)
            else:
                self.c.set_keyframe_value(motion, channel, old_time,
                                          value)
        except Exception:
            return
        self.selected_key = (motion, channel, new_time)
        self.draw_graph()
        self.draw_timeline()
        self.draw()

    def _graph_double(self, event):
        geom = self._graph_geom
        if not geom:
            return
        t, value = self._graph_values(event)
        try:
            self.c.add_keyframe(geom["motion"], geom["channel"], t, value,
                                self.interp_var.get())
        except Exception as exc:
            messagebox.showerror("Add key", str(exc))
            return
        self.selected_key = (geom["motion"], geom["channel"], t)
        self.refresh()

    def _key_release(self, _event):
        if self._clip_drag:
            self._clip_drag = None
            self.c.end_transaction()
            self.refresh()
        if self._key_drag:
            self._key_drag = None
            self.c.end_transaction()
            self.refresh()

    def add_key_at_playhead(self):
        current = self._current_channel()
        if not current:
            messagebox.showinfo(
                "XSX Studio",
                "No channel selected. Create a template with "
                "animation, or add a channel from code.")
            return
        motion, channel = current
        duration = self.c.project.motions_by_name[motion].duration
        self._add_key(motion, channel,
                      round(min(self.c.time, duration), 3))

    def delete_selected_key(self):
        if not self.selected_key:
            messagebox.showinfo("XSX Studio",
                                "Select a keyframe first.")
            return
        motion, channel, t = self.selected_key

        def delete():
            self.c.delete_keyframe(motion, channel, t)
            self.selected_key = None
        self._guard(delete)

    def _apply_interp(self, _event=None):
        if not self.selected_key:
            return
        motion, channel, t = self.selected_key
        self._guard(lambda: self.c.set_keyframe_interp(
            motion, channel, t, self.interp_var.get()))

    def _on_delete_key(self, _event):
        focus = self.focus_get()
        if focus is not None and focus.winfo_class() in (
                "Entry", "Text", "TEntry", "TCombobox"):
            return
        if self.selected_key:
            self.delete_selected_key()
        elif self.c.selected and self.c.selected[0] == "element2d":
            self.delete_element()

    # ------------------------------------------------------------ misc
    def open(self):
        path = filedialog.askdirectory(title="Open XSX project folder")
        if not path:
            path = filedialog.askopenfilename(
                filetypes=[("XSX Project", "*.xsx.json")])
        if path:
            self._open_path(path)

    def save(self):
        if not self.c.project:
            return
        try:
            target = self.c.path or filedialog.askdirectory(
                title="Save project into folder")
            if target:
                self.c.save(target)
                self.refresh()
        except Exception as exc:
            messagebox.showerror("Save", str(exc))

    def save_as(self):
        if not self.c.project:
            return
        path = filedialog.askdirectory(title="Save project as folder")
        if path:
            self._guard(lambda: self.c.save_as(path))

    def import_asset(self):
        path = filedialog.askopenfilename()
        if path:
            # Library import also registers the project asset.
            self._guard(lambda: self.c.asset_library_import(path))

    def set_time(self, t):
        if not self.c.project:
            return
        self.c.set_time(t)
        if self.c.project.duration:
            self.scrub.set(self.c.time / self.c.project.duration * 1000)
        self.draw()
        self.draw_timeline()
        self.draw_graph()

    def toggle(self):
        self.c.playing = not self.c.playing
        if self.c.playing:
            self._tick()

    def _tick(self):
        if not self.c.playing or not self.c.project:
            return
        t = self.c.time + 1 / max(self.c.project.fps, 1)
        if t > self.c.project.duration:
            t = 0
        self.set_time(t)
        self.after(int(1000 / max(self.c.project.fps, 1)), self._tick)

    def run_code(self):
        result = self.c.run_code(self.code.get("1.0", "end"))
        if result["ok"]:
            self.refresh()
        else:
            messagebox.showerror("Code", result["error"][-2000:])

    def render(self):
        if not self.c.project:
            return
        job = self.c.start_render()
        self._poll(job)

    def _poll(self, job):
        self.jobs.config(
            text=f"Render: {job.state} {job.progress}% "
                 f"{job.error or ''} files={len(job.files)}")
        if job.state in ("queued", "running", "cancelling"):
            self.after(300, lambda: self._poll(job))

    def blender(self):
        try:
            status = self.c.blender.launch()
            messagebox.showinfo("Blender", f"Launched {status['path']}")
        except Exception as exc:
            messagebox.showerror("Blender", str(exc))


def main():
    StudioApp().mainloop()


if __name__ == "__main__":
    main()
