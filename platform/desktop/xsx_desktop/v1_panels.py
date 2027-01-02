"""V1 desktop panels, wired to the ACTIVE project.

Every panel receives the StudioController and an ``on_change``
callback.  All edits go through controller integration methods
(undoable, persisted via controller save); nothing here owns an
isolated engine instance.  Long operations (QC, sim, mixdown,
comp export) run in background threads with progress + cancel.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, filedialog, simpledialog, ttk

BG = "#141824"
PANEL = "#1c2233"
ACCENT = "#2a3350"
TEXT = "#e8eefc"
MUTED = "#9fd8ff"
ERROR = "#ff9f9f"


def _btn(parent, text, cmd):
    return tk.Button(parent, text=text, command=cmd, bg=ACCENT,
                     fg="white", relief="flat", padx=8, pady=4,
                     activebackground="#3a4670")


def _label(parent, text=""):
    return tk.Label(parent, text=text, fg=MUTED, bg=BG, anchor="w",
                    wraplength=900, justify="left")


def _entry(parent, value="", width=14):
    var = tk.StringVar(value=str(value))
    tk.Entry(parent, textvariable=var, width=width, bg="#111625",
             fg=TEXT, relief="flat").pack(side="left", padx=2)
    return var


def _combo(parent, values, value=None, width=18):
    var = tk.StringVar(value=value or (values[0] if values else ""))
    box = ttk.Combobox(parent, textvariable=var, state="readonly",
                       values=list(values), width=width)
    box.pack(side="left", padx=2)
    return var, box


class _Panel(tk.Frame):
    def __init__(self, master, controller, on_change=None):
        super().__init__(master, bg=BG)
        self.c = controller
        self.on_change = on_change or (lambda: None)
        self.status = _label(self)
        self._job = None
        self._photo = None

    def _finish(self):
        self.status.pack(fill="x", padx=8, pady=2)
        self.refresh()

    def guard(self, fn, refresh=True):
        try:
            result = fn()
        except Exception as exc:
            self.status.config(text=str(exc), fg=ERROR)
            return None
        self.status.config(fg=MUTED)
        if refresh:
            self.refresh()
            self.on_change()
        return result

    def refresh(self):
        if not self.c.project:
            self.status.config(text="No project open.")

    def run_job(self, name, fn, on_done=None):
        """Background thread with progress label + cancel button."""
        if self._job and self._job.state == "running":
            self.status.config(text=f"{self._job.name} still "
                                    "running; cancel it first.",
                               fg=ERROR)
            return None
        self._job = self.c.run_background(name, fn)
        self._job_on_done = on_done
        self.status.config(text=f"{name}: running…", fg=MUTED)
        self.after(100, self._poll_job)
        return self._job

    def _poll_job(self):
        job = self._job
        if job is None:
            return
        if job.state == "running":
            total = job.total or "?"
            self.status.config(
                text=f"{job.name}: {job.done}/{total} {job.label} "
                     "(Cancel button stops it)")
            self.after(120, self._poll_job)
            return
        if job.state == "done":
            self.status.config(text=f"{job.name}: done. "
                                    f"{job.label}", fg=MUTED)
            if getattr(self, "_job_on_done", None):
                self._job_on_done(job.result)
        elif job.state == "cancelled":
            self.status.config(text=f"{job.name}: cancelled.",
                               fg=ERROR)
        else:
            self.status.config(text=f"{job.name} failed: "
                                    f"{job.error}", fg=ERROR)
        self.refresh()
        self.on_change()

    def cancel_job(self):
        if self._job and self._job.state == "running":
            self._job.cancel()
            self.status.config(text=f"Cancelling {self._job.name}…")


class NodeEditorFrame(_Panel):
    """Edits project.node_graph via the controller."""

    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        self.selected = None
        self._drag = None
        self._pos = {}
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.type_var, self.type_box = _combo(bar, [], width=24)
        _btn(bar, "Add node", self.add_node).pack(side="left", padx=2)
        _btn(bar, "Delete node", self.delete_node).pack(
            side="left", padx=2)
        _btn(bar, "Evaluate", self.evaluate).pack(side="left", padx=2)
        bar2 = tk.Frame(self, bg=BG)
        bar2.pack(fill="x")
        _label(bar2, "Connect selected →").pack(side="left")
        self.target_var, self.target_box = _combo(bar2, [], width=16)
        _btn(bar2, "Connect", self.connect).pack(side="left", padx=2)
        _label(bar2, "Param").pack(side="left", padx=(8, 0))
        self.param_var, self.param_box = _combo(bar2, [], width=12)
        self.param_value = _entry(bar2, "", 10)
        _btn(bar2, "Set param", self.set_param).pack(side="left",
                                                     padx=2)
        self.canvas = tk.Canvas(self, bg="#0d1019", height=150,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._dragging)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.connections = tk.Listbox(self, height=3, bg=PANEL,
                                      fg=TEXT, relief="flat")
        self.connections.pack(fill="x")
        _btn(self, "Disconnect selected connection",
             self.disconnect).pack(anchor="w", padx=4, pady=2)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        try:
            state = self.c.node_graph_state()
        except Exception as exc:
            self.status.config(text=f"Node graph error: {exc}",
                               fg=ERROR)
            return
        self._state = state
        if not self.type_var.get():
            self.type_var.set(state["types"][0])
        self.type_box.config(values=state["types"])
        ids = [n["id"] for n in state["nodes"]]
        self.target_box.config(values=ids)
        if self.selected not in ids:
            self.selected = ids[0] if ids else None
        node = next((n for n in state["nodes"]
                     if n["id"] == self.selected), None)
        params = list(node["params"]) if node else []
        self.param_box.config(values=params)
        if params and self.param_var.get() not in params:
            self.param_var.set(params[0])
            self.param_value.set(node["params"][params[0]])
        self._pos = {}
        for index, entry in enumerate(state["nodes"]):
            x, y = entry["position"]
            if not x and not y:
                x, y = 30 + (index % 5) * 160, 30 + (index // 5) * 70
            self._pos[entry["id"]] = (x, y)
        self.connections.delete(0, "end")
        for conn in state["connections"]:
            self.connections.insert(
                "end", f"{conn['from_node']}.{conn['from_socket']} "
                       f"→ {conn['to_node']}.{conn['to_socket']}")
        issues = [i["message"] for i in state["issues"]]
        self.status.config(
            text=f"Project graph '{state['name']}': "
                 f"{len(ids)} nodes, "
                 f"{len(state['connections'])} connections"
                 + (f" · issues: {'; '.join(issues)}" if issues
                    else " · valid"),
            fg=ERROR if issues else MUTED)
        self._redraw()

    def _redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        for conn in self._state["connections"]:
            x1, y1 = self._pos.get(conn["from_node"], (0, 0))
            x2, y2 = self._pos.get(conn["to_node"], (0, 0))
            canvas.create_line(x1 + 140, y1 + 22, x2, y2 + 22,
                               fill=MUTED, width=2)
        for entry in self._state["nodes"]:
            x, y = self._pos[entry["id"]]
            fill = "#3a4670" if entry["id"] == self.selected \
                else PANEL
            canvas.create_rectangle(x, y, x + 140, y + 44, fill=fill,
                                    outline=MUTED)
            canvas.create_text(x + 70, y + 14, text=entry["id"],
                               fill="white")
            canvas.create_text(x + 70, y + 32, text=entry["type"],
                               fill=MUTED, font=("Segoe UI", 8))

    def add_node(self):
        count = len(self._pos)
        node_id = self.guard(lambda: self.c.add_node(
            self.type_var.get(),
            position=(30 + (count % 5) * 160,
                      30 + (count // 5) * 70)))
        if node_id:
            self.selected = node_id
            self.refresh()

    def delete_node(self):
        if self.selected:
            self.guard(lambda: self.c.delete_node(self.selected))

    def connect(self):
        if self.selected and self.target_var.get():
            self.guard(lambda: self.c.connect_first_compatible(
                self.selected, self.target_var.get()))

    def disconnect(self):
        selection = self.connections.curselection()
        if not selection:
            return
        conn = self._state["connections"][selection[0]]
        self.guard(lambda: self.c.disconnect_nodes(
            conn["from_node"], conn["from_socket"],
            conn["to_node"], conn["to_socket"]))

    def set_param(self):
        if self.selected and self.param_var.get():
            self.guard(lambda: self.c.set_node_param(
                self.selected, self.param_var.get(),
                self.param_value.get()))

    def evaluate(self):
        result = self.c.evaluate_node_graph()
        if result["ok"]:
            self.status.config(
                text=f"Evaluated at t={result['time']:.2f}s: "
                     f"{result['outputs']}", fg=MUTED)
        else:
            self.status.config(
                text=f"Evaluate failed: {result['error']}",
                fg=ERROR)

    def _press(self, event):
        for node_id, (x, y) in self._pos.items():
            if x <= event.x <= x + 140 and y <= event.y <= y + 44:
                self.selected = node_id
                self._drag = (node_id, event.x - x, event.y - y)
                break
        self.refresh()

    def _dragging(self, event):
        if self._drag:
            node_id, dx, dy = self._drag
            self._pos[node_id] = (event.x - dx, event.y - dy)
            self._redraw()

    def _release(self, _event):
        if self._drag:
            node_id = self._drag[0]
            x, y = self._pos[node_id]
            self._drag = None
            self.guard(lambda: self.c.move_node(node_id, x, y))


class DrawFrame(_Panel):
    """Draws on the active cel; displays the real composite."""

    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        self.colour = "#111111"
        self._points = []
        self._target = None
        self._image_size = (640, 360)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.tool_var, _ = _combo(
            bar, ["brush", "pencil", "eraser"], "brush", 9)
        _label(bar, "Size").pack(side="left")
        self.size = tk.Scale(bar, from_=1, to=80,
                             orient="horizontal", bg=BG, fg=TEXT,
                             highlightthickness=0, length=90)
        self.size.set(12)
        self.size.pack(side="left")
        _btn(bar, "Colour", self.pick_colour).pack(side="left",
                                                   padx=2)
        _btn(bar, "Add cel", self.add_cel).pack(side="left", padx=2)
        _btn(bar, "Prev cel", lambda: self.step_cel(-1)).pack(
            side="left", padx=2)
        _btn(bar, "Next cel", lambda: self.step_cel(1)).pack(
            side="left", padx=2)
        _btn(bar, "Add layer", self.add_layer).pack(side="left",
                                                    padx=2)
        _btn(bar, "Export PNG…", self.export_png).pack(side="left",
                                                       padx=2)
        self.canvas = tk.Canvas(self, bg="white", height=190,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._start)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._end)
        self.canvas.bind("<Configure>", lambda _e: self._show())
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        try:
            self._target = self.c.ensure_draw_target()
            composite = self.c.composite_cel(
                self._target["sequence_id"],
                self._target["cel_index"],
                onion=bool(getattr(self.c, "onion_enabled", False)))
        except Exception as exc:
            self.status.config(text=f"Draw target error: {exc}",
                               fg=ERROR)
            return
        self._composite = composite
        self._image_size = composite.size
        sequences = self.c.cel_sequences()
        count = next((len(s["asset_ids"]) for s in sequences
                      if s["id"] == self._target["sequence_id"]), 1)
        bitmap = self.c.bitmap_state()
        self.status.config(
            text=f"Cels '{self._target['sequence_id']}' cel "
                 f"{self._target['cel_index'] + 1}/{count} · "
                 f"composite {composite.width}x{composite.height} "
                 f"· canonical bitmap: "
                 f"{bitmap['editor'] or 'not present'}", fg=MUTED)
        self._show()

    def _show(self):
        composite = getattr(self, "_composite", None)
        if composite is None:
            return
        width = max(50, self.canvas.winfo_width())
        height = max(50, self.canvas.winfo_height())
        scale = min(width / composite.width,
                    height / composite.height)
        size = (max(1, int(composite.width * scale)),
                max(1, int(composite.height * scale)))
        try:
            from PIL import ImageTk
            self._photo = ImageTk.PhotoImage(
                composite.resize(size))
        except Exception as exc:
            self.status.config(text=f"Composite display failed: "
                                    f"{exc}", fg=ERROR)
            return
        self._shown_size = size
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw",
                                 image=self._photo)

    def _bitmap_point(self, event):
        shown_w, shown_h = getattr(self, "_shown_size",
                                   self._image_size)
        return (event.x / max(1, shown_w) * self._image_size[0],
                event.y / max(1, shown_h) * self._image_size[1])

    def pick_colour(self):
        _rgb, chosen = colorchooser.askcolor(color=self.colour)
        if chosen:
            self.colour = chosen

    def add_cel(self):
        target = self._target or self.c.ensure_draw_target()
        self.guard(lambda: self.c.add_cel(
            target["sequence_id"], blank=True))

    def step_cel(self, direction):
        target = self._target or self.c.ensure_draw_target()
        sequences = self.c.cel_sequences()
        count = next(len(s["asset_ids"]) for s in sequences
                     if s["id"] == target["sequence_id"])
        index = max(0, min(count - 1,
                           target["cel_index"] + direction))
        self.guard(lambda: self.c.set_draw_target(
            target["sequence_id"], index))

    def add_layer(self):
        target = self._target or self.c.ensure_draw_target()
        self.guard(lambda: self.c.add_cel_layer(
            target["sequence_id"], target["cel_index"]))

    def export_png(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".png", filetypes=[("PNG", "*.png")])
        if path:
            result = self.guard(
                lambda: self.c.export_draw_png(path), refresh=False)
            if result:
                self.status.config(text=f"Exported {result}")

    def _start(self, event):
        self._points = [self._bitmap_point(event)]
        self._screen = [(event.x, event.y)]

    def _move(self, event):
        if self._points:
            x0, y0 = self._screen[-1]
            self.canvas.create_line(
                x0, y0, event.x, event.y,
                width=max(1, self.size.get() // 2),
                fill=self.colour if self.tool_var.get() != "eraser"
                else "#ff5d73", capstyle="round")
            self._points.append(self._bitmap_point(event))
            self._screen.append((event.x, event.y))

    def _end(self, _event):
        if not self._points:
            return
        points, self._points = self._points, []
        result = self.guard(lambda: self.c.draw_stroke_composite(
            points, tool=self.tool_var.get(),
            size=float(self.size.get()), colour=self.colour),
            refresh=False)
        if result is not None:
            # Display the actual post-stroke composite immediately.
            self._composite = result["composite"]
            self._image_size = result["composite"].size
            self._show()
            self.status.config(
                text=f"Stroke applied to "
                     f"{result['sequence_id']} cel "
                     f"{result['cel_index'] + 1}; composite "
                     f"{'changed' if result['changed'] else 'unchanged'}"
                     f" ({result['pixel_hash'][:12]})", fg=MUTED)
            self.on_change()


class TimelineProFrame(_Panel):
    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Track").pack(side="left")
        self.track_name = _entry(bar, "shape_1.x", 16)
        _btn(bar, "Add track", lambda: self.guard(
            lambda: self.c.timeline_pro_add_track(
                self.track_name.get()))).pack(side="left", padx=2)
        _label(bar, "Key t/value").pack(side="left")
        self.key_time = _entry(bar, "0", 6)
        self.key_value = _entry(bar, "0", 8)
        _btn(bar, "Add key", self.add_key).pack(side="left", padx=2)
        _btn(bar, "Delete key", lambda: self.guard(
            lambda: self.c.timeline_pro_delete_key(
                self.track_name.get(),
                float(self.key_time.get())))).pack(side="left",
                                                    padx=2)
        bar2 = tk.Frame(self, bg=BG)
        bar2.pack(fill="x")
        _label(bar2, "Clip name/lane/start/dur").pack(side="left")
        self.clip_name = _entry(bar2, "clip1", 10)
        self.clip_lane = _entry(bar2, "main", 8)
        self.clip_start = _entry(bar2, "0", 6)
        self.clip_duration = _entry(bar2, "1", 6)
        _btn(bar2, "Add clip", self.add_clip).pack(side="left",
                                                   padx=2)
        _btn(bar2, "Move clip to start", lambda: self.guard(
            lambda: self.c.timeline_pro_move_clip(
                self.clip_name.get(),
                float(self.clip_start.get())))).pack(side="left",
                                                      padx=2)
        _btn(bar2, "Delete clip", lambda: self.guard(
            lambda: self.c.timeline_pro_delete_clip(
                self.clip_name.get()))).pack(side="left", padx=2)
        _btn(bar2, "Marker at playhead", self.add_marker).pack(
            side="left", padx=2)
        _btn(bar2, "Sample at playhead", self.sample).pack(
            side="left", padx=2)
        _label(self, "Tracks named <element_id>.x / .y / .opacity "
                     "drive the viewport preview.").pack(
                         anchor="w", padx=8)
        self.listing = tk.Listbox(self, height=6, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.timeline_pro_state()
        self.listing.delete(0, "end")
        for track in state["tracks"]:
            keys = ", ".join(f"{k['time']:g}s={k['value']}"
                             for k in track["keys"])
            self.listing.insert(
                "end", f"track {track['name']}: {keys or 'no keys'}")
        for clip in state["clips"]:
            self.listing.insert(
                "end", f"clip {clip['name']} lane {clip['lane']} "
                       f"{clip['start']:g}–"
                       f"{clip['start'] + clip['duration']:g}s")
        for marker in state["markers"]:
            self.listing.insert(
                "end", f"marker {marker['name']} @ "
                       f"{marker['time']:g}s")
        self.status.config(
            text=f"TimelinePro '{state['name']}' "
                 f"{state['duration']:g}s @ {state['fps']:g}fps · "
                 f"sample@playhead {state['sample']}", fg=MUTED)

    def add_key(self):
        value = self.key_value.get()
        try:
            value = float(value)
        except ValueError:
            pass
        self.guard(lambda: self.c.timeline_pro_add_key(
            self.track_name.get(), float(self.key_time.get()),
            value))

    def add_clip(self):
        self.guard(lambda: self.c.timeline_pro_add_clip(
            self.clip_name.get(), self.clip_lane.get(),
            float(self.clip_start.get()),
            float(self.clip_duration.get())))

    def add_marker(self):
        name = simpledialog.askstring("Marker", "Marker name")
        if name:
            self.guard(lambda: self.c.timeline_pro_add_marker(
                self.c.time, name))

    def sample(self):
        result = self.c.timeline_pro_sample()
        self.status.config(text=f"t={result['time']:.2f}s values="
                                f"{result['values']} clips="
                                f"{result['clips']}", fg=MUTED)


class AudioFrame(_Panel):
    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Track").pack(side="left")
        self.track_id = _entry(bar, "music1", 12)
        _btn(bar, "Add track", lambda: self.guard(
            lambda: self.c.audio_ws_add_track(
                self.track_id.get()))).pack(side="left", padx=2)
        _label(bar, "Gain dB").pack(side="left")
        self.gain = _entry(bar, "0", 6)
        _btn(bar, "Set gain", lambda: self.guard(
            lambda: self.c.audio_ws_set_track(
                self.track_id.get(),
                gain_db=float(self.gain.get())))).pack(side="left",
                                                        padx=2)
        _btn(bar, "Mute/Unmute", self.toggle_mute).pack(side="left",
                                                        padx=2)
        _btn(bar, "Delete track", lambda: self.guard(
            lambda: self.c.audio_ws_delete_track(
                self.track_id.get()))).pack(side="left", padx=2)
        bar2 = tk.Frame(self, bg=BG)
        bar2.pack(fill="x")
        _label(bar2, "Clip id / asset / start").pack(side="left")
        self.clip_id = _entry(bar2, "clip1", 10)
        self.asset_var, self.asset_box = _combo(bar2, [], width=16)
        self.clip_start = _entry(bar2, "0", 6)
        _btn(bar2, "Add clip", self.add_clip).pack(side="left",
                                                   padx=2)
        _btn(bar2, "Move clip", lambda: self.guard(
            lambda: self.c.audio_ws_move_clip(
                self.track_id.get(), self.clip_id.get(),
                float(self.clip_start.get())))).pack(side="left",
                                                      padx=2)
        _btn(bar2, "Delete clip", lambda: self.guard(
            lambda: self.c.audio_ws_delete_clip(
                self.track_id.get(),
                self.clip_id.get()))).pack(side="left", padx=2)
        bar3 = tk.Frame(self, bg=BG)
        bar3.pack(fill="x")
        _label(bar3, "Master dB").pack(side="left")
        self.master_gain = _entry(bar3, "0", 6)
        _btn(bar3, "Set master", lambda: self.guard(
            lambda: self.c.audio_ws_set_master(
                float(self.master_gain.get())))).pack(side="left",
                                                       padx=2)
        _btn(bar3, "Mixdown WAV…", self.mixdown).pack(side="left",
                                                      padx=2)
        _btn(bar3, "Cancel job", self.cancel_job).pack(side="left",
                                                       padx=2)
        self.listing = tk.Listbox(self, height=6, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.audio_workspace_state()
        self._state = state
        assets = [a.id for a in self.c.project.assets]
        self.asset_box.config(values=assets)
        if assets and self.asset_var.get() not in assets:
            self.asset_var.set(assets[0])
        self.listing.delete(0, "end")
        for track in state["tracks"]:
            clips = ", ".join(
                f"{clip['id']}@{clip['start_sample']}"
                for clip in track["clips"])
            self.listing.insert(
                "end", f"{track['id']} ({track['kind']}) "
                       f"{track['gain_db']:g}dB pan {track['pan']:g}"
                       f"{' MUTED' if track['muted'] else ''}"
                       f"{' SOLO' if track['solo'] else ''}: "
                       f"{clips or 'no clips'}")
        self.status.config(
            text=f"Audio workspace {state['sample_rate']}Hz · "
                 f"master {state['master_gain_db']:g}dB · audible "
                 f"{state['audible_tracks']} · syncs to project "
                 "audio for render/export", fg=MUTED)

    def toggle_mute(self):
        track = next((t for t in self._state["tracks"]
                      if t["id"] == self.track_id.get()), None)
        if track:
            self.guard(lambda: self.c.audio_ws_set_track(
                track["id"], muted=not track["muted"]))

    def add_clip(self):
        self.guard(lambda: self.c.audio_ws_add_clip(
            self.track_id.get(), self.clip_id.get(),
            self.asset_var.get(), start=float(self.clip_start.get())))

    def mixdown(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if path:
            self.run_job("Audio mixdown", lambda progress, cancelled:
                         self.c.audio_ws_mixdown(
                             path, progress=progress,
                             cancelled=cancelled))


class CompFrame(_Panel):
    BLENDS = ("normal", "multiply", "screen", "overlay",
              "soft_light", "hard_light", "darken", "lighten",
              "difference", "add")

    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        self.colour = "#3366e6"
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Layer").pack(side="left")
        self.layer_id = _entry(bar, "layer1", 12)
        _btn(bar, "Colour", self.pick_colour).pack(side="left",
                                                   padx=2)
        _btn(bar, "Add solid", lambda: self.guard(
            lambda: self.c.comp_add_solid_layer(
                self.layer_id.get(), self.colour))).pack(
                    side="left", padx=2)
        _btn(bar, "Add cel layer", lambda: self.guard(
            lambda: self.c.comp_add_cel_layer(
                self.layer_id.get()))).pack(side="left", padx=2)
        _btn(bar, "Delete", lambda: self.guard(
            lambda: self.c.comp_delete_layer(
                self.layer_id.get()))).pack(side="left", padx=2)
        bar2 = tk.Frame(self, bg=BG)
        bar2.pack(fill="x")
        _label(bar2, "Opacity").pack(side="left")
        self.opacity = tk.Scale(bar2, from_=0, to=100,
                                orient="horizontal", bg=BG, fg=TEXT,
                                highlightthickness=0, length=90)
        self.opacity.set(100)
        self.opacity.pack(side="left")
        self.blend_var, _ = _combo(bar2, self.BLENDS, "normal", 11)
        _btn(bar2, "Apply", lambda: self.guard(
            lambda: self.c.comp_set_layer(
                self.layer_id.get(),
                opacity=self.opacity.get() / 100,
                blend_mode=self.blend_var.get()))).pack(side="left",
                                                         padx=2)
        _btn(bar2, "Show/Hide", self.toggle_visible).pack(
            side="left", padx=2)
        _btn(bar2, "Move up", lambda: self.move(1)).pack(
            side="left", padx=2)
        _btn(bar2, "Move down", lambda: self.move(-1)).pack(
            side="left", padx=2)
        _btn(bar2, "Render preview", self.render).pack(side="left",
                                                       padx=2)
        _btn(bar2, "Export PNG…", self.export).pack(side="left",
                                                    padx=2)
        _btn(bar2, "Cancel job", self.cancel_job).pack(side="left",
                                                       padx=2)
        self.listing = tk.Listbox(self, height=4, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="x")
        self.listing.bind("<<ListboxSelect>>", self._select)
        self.canvas = tk.Canvas(self, bg="#0d1019", height=130,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.comp_state()
        self._state = state
        self.listing.delete(0, "end")
        for layer in state["layers"]:
            self.listing.insert(
                "end", f"{layer['id']} src={layer['source'] or 'solid'}"
                       f" {layer['blend_mode']} "
                       f"opacity {layer['opacity']:g}"
                       f"{'' if layer['visible'] else ' HIDDEN'}")
        self.status.config(
            text=f"Comp stack {state['width']}x{state['height']} · "
                 f"{len(state['layers'])} layers (bottom first)",
            fg=MUTED)

    def _select(self, _event):
        selection = self.listing.curselection()
        if selection:
            layer = self._state["layers"][selection[0]]
            self.layer_id.set(layer["id"])
            self.opacity.set(round(layer["opacity"] * 100))
            self.blend_var.set(layer["blend_mode"])

    def pick_colour(self):
        _rgb, chosen = colorchooser.askcolor(color=self.colour)
        if chosen:
            self.colour = chosen

    def toggle_visible(self):
        layer = next((entry for entry in self._state["layers"]
                      if entry["id"] == self.layer_id.get()), None)
        if layer:
            self.guard(lambda: self.c.comp_set_layer(
                layer["id"], visible=not layer["visible"]))

    def move(self, direction):
        ids = [entry["id"] for entry in self._state["layers"]]
        if self.layer_id.get() in ids:
            index = ids.index(self.layer_id.get()) + direction
            self.guard(lambda: self.c.comp_move_layer(
                self.layer_id.get(), index))

    def render(self):
        def done(image):
            from PIL import ImageTk
            width = max(50, self.canvas.winfo_width())
            height = max(50, self.canvas.winfo_height())
            scale = min(width / image.width, height / image.height)
            self._photo = ImageTk.PhotoImage(image.resize(
                (max(1, int(image.width * scale)),
                 max(1, int(image.height * scale)))))
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, anchor="nw",
                                     image=self._photo)
        self.run_job("Comp render",
                     lambda progress, cancelled:
                     self.c.render_comp(), on_done=done)

    def export(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".png", filetypes=[("PNG", "*.png")])
        if path:
            self.run_job("Comp export",
                         lambda progress, cancelled:
                         self.c.export_comp_png(path))


class AssetsFrame(_Panel):
    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Search").pack(side="left")
        self.query = _entry(bar, "", 18)
        _btn(bar, "Search", self.refresh).pack(side="left", padx=2)
        _btn(bar, "Import…", self.import_asset).pack(side="left",
                                                     padx=2)
        _btn(bar, "Relink from folder…", self.relink).pack(
            side="left", padx=2)
        _btn(bar, "Thumbnail", self.thumbnail).pack(side="left",
                                                    padx=2)
        _btn(bar, "Remove", self.remove).pack(side="left", padx=2)
        bar2 = tk.Frame(self, bg=BG)
        bar2.pack(fill="x")
        _label(bar2, "Tags (comma separated)").pack(side="left")
        self.tags = _entry(bar2, "", 24)
        _btn(bar2, "Set tags", self.set_tags).pack(side="left",
                                                   padx=2)
        self.listing = tk.Listbox(self, height=7, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self, bg="#0d1019", height=90,
                                highlightthickness=0)
        self.canvas.pack(fill="x")
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.asset_library_state(
            query=self.query.get() if hasattr(self, "query") else "")
        self._state = state
        self.listing.delete(0, "end")
        for record in state["records"]:
            self.listing.insert(
                "end", f"{'MISSING ' if record['missing'] else ''}"
                       f"{record['id']} [{record['kind']}] "
                       f"{record['category']} "
                       f"tags={','.join(record['tags'])} "
                       f"{record['path']}")
        warnings = [w["message"] for w in state["warnings"]]
        self.status.config(
            text=f"Asset library @ {state['root']} · "
                 f"{len(state['records'])} records · categories "
                 f"{state['categories']}"
                 + (f" · {'; '.join(warnings)}" if warnings else ""),
            fg=ERROR if any(r["missing"]
                            for r in state["records"]) else MUTED)

    def _selected_id(self):
        selection = self.listing.curselection()
        if selection and selection[0] < len(self._state["records"]):
            return self._state["records"][selection[0]]["id"]
        self.status.config(text="Select an asset first.", fg=ERROR)
        return None

    def import_asset(self):
        path = filedialog.askopenfilename(title="Import asset")
        if path:
            tags = [t.strip() for t in self.tags.get().split(",")
                    if t.strip()]
            self.guard(lambda: self.c.asset_library_import(
                path, tags=tags))

    def relink(self):
        directory = filedialog.askdirectory(
            title="Search folder for missing assets")
        if directory:
            result = self.guard(
                lambda: self.c.asset_library_relink([directory]),
                refresh=False)
            if result is not None:
                self.status.config(text=f"Relink: {result}")
                self.refresh()
                self.on_change()

    def set_tags(self):
        asset_id = self._selected_id()
        if asset_id:
            tags = [t.strip() for t in self.tags.get().split(",")
                    if t.strip()]
            self.guard(lambda: self.c.asset_library_set_tags(
                asset_id, tags))

    def remove(self):
        asset_id = self._selected_id()
        if asset_id:
            self.guard(lambda: self.c.asset_library_remove(asset_id))

    def thumbnail(self):
        asset_id = self._selected_id()
        if not asset_id:
            return
        result = self.guard(
            lambda: self.c.asset_library_thumbnail(asset_id),
            refresh=False)
        if result:
            try:
                from PIL import Image, ImageTk
                image = Image.open(result["thumbnail"])
                image.thumbnail((160, 90))
                self._photo = ImageTk.PhotoImage(image)
                self.canvas.delete("all")
                self.canvas.create_image(0, 0, anchor="nw",
                                         image=self._photo)
            except Exception as exc:
                self.status.config(text=f"Thumbnail display "
                                        f"failed: {exc}", fg=ERROR)
                return
            self.status.config(
                text=f"Thumbnail ({result['thumbnail_kind']}): "
                     f"{result['thumbnail']}", fg=MUTED)
            self.refresh()


class QCFrame(_Panel):
    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _btn(bar, "Run DirectorQC", self.run).pack(side="left",
                                                   padx=2)
        _btn(bar, "Cancel", self.cancel_job).pack(side="left",
                                                  padx=2)
        _label(bar, "Checks real project frames (cels/comp/"
                    "viewport), shots, audio, missing assets."
               ).pack(side="left", padx=6)
        self.listing = tk.Listbox(self, height=8, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        if getattr(self.c, "last_qc", None):
            self._show(self.c.last_qc)
        else:
            self.status.config(text="QC not run yet for this "
                                    "project.", fg=MUTED)

    def _show(self, result):
        self.listing.delete(0, "end")
        for issue in result["issues"]:
            self.listing.insert(
                "end", f"[{issue['severity']}] {issue['code']}: "
                       f"{issue['message']} → {issue['action']}")
        if not result["issues"]:
            self.listing.insert("end", "No issues found.")
        self.status.config(
            text=f"QC {'PASSED' if result['passed'] else 'FAILED'}"
                 f" · frames {result['frames_checked']} "
                 f"({result['frame_source']}) · shots "
                 f"{result['shots_checked']} · audio "
                 f"{'checked' if result['audio_checked'] else 'none'}"
                 f" · {result['summary']}",
            fg=MUTED if result["passed"] else ERROR)

    def run(self):
        self.run_job("DirectorQC",
                     lambda progress, cancelled: self.c.run_qc(
                         progress=progress, cancelled=cancelled),
                     on_done=self._show)


class CharacterFrame(_Panel):
    KINDS = ("humanoid", "cartoon", "quadruped", "bird",
             "mechanical", "facial_morph")

    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Name").pack(side="left")
        self.name = _entry(bar, "Hero", 14)
        self.kind_var, _ = _combo(bar, self.KINDS, "humanoid", 13)
        _btn(bar, "Add from template", lambda: self.guard(
            lambda: self.c.character_add_from_template(
                self.name.get(), self.kind_var.get()))).pack(
                    side="left", padx=2)
        _btn(bar, "Validate rig", self.validate).pack(side="left",
                                                      padx=2)
        _btn(bar, "Remove", lambda: self.guard(
            lambda: self.c.character_remove(
                self.name.get()))).pack(side="left", padx=2)
        self.listing = tk.Listbox(self, height=8, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.character_state()
        self._state = state
        self.listing.delete(0, "end")
        for character in state["characters"]:
            validation = character["validation"]
            self.listing.insert(
                "end", f"{character['name']}: "
                       f"{character['bone_count']} bones · rig "
                       f"{'OK' if validation['ok'] else 'INVALID'}"
                       + (f" errors={validation['errors']}"
                          if validation["errors"] else "")
                       + (f" warnings={validation['warnings']}"
                          if validation["warnings"] else ""))
            self.listing.insert(
                "end", "  bones: " + ", ".join(
                    character["bones"][:14]) + "…")
        self.status.config(
            text=f"{len(state['characters'])} characters · "
                 f"{len(state['templates'])} stored templates",
            fg=MUTED)

    def validate(self):
        result = self.guard(
            lambda: self.c.character_validate(self.name.get()),
            refresh=False)
        if result is not None:
            self.status.config(text=f"Rig validation: {result}",
                               fg=MUTED if result["ok"] else ERROR)


class SimFrame(_Panel):
    KINDS = ("particles", "cloth", "rigid", "soft", "fluid",
             "hair", "smoke", "fire", "water", "destruction",
             "glow", "weather", "magic", "custom", "static")

    def __init__(self, master, controller, on_change=None):
        super().__init__(master, controller, on_change)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        _label(bar, "Request").pack(side="left")
        self.request_id = _entry(bar, "sim1", 12)
        self.kind_var, _ = _combo(bar, self.KINDS, "particles", 12)
        _btn(bar, "Add request", lambda: self.guard(
            lambda: self.c.sim_add_request(
                self.request_id.get(),
                self.kind_var.get()))).pack(side="left", padx=2)
        _btn(bar, "Run (preview)", self.run).pack(side="left",
                                                  padx=2)
        _btn(bar, "Delete", lambda: self.guard(
            lambda: self.c.sim_delete_request(
                self.request_id.get()))).pack(side="left", padx=2)
        _btn(bar, "Cancel job", self.cancel_job).pack(side="left",
                                                      padx=2)
        self.listing = tk.Listbox(self, height=8, bg=PANEL, fg=TEXT,
                                  relief="flat")
        self.listing.pack(fill="both", expand=True)
        self._finish()

    def refresh(self):
        if not self.c.project:
            return super().refresh()
        state = self.c.sim_state()
        self._state = state
        self.listing.delete(0, "end")
        for request in state["requests"]:
            cap = request["capability"]
            self.listing.insert(
                "end", f"{request['id']} [{request['kind']}] "
                       f"{cap['status']} via {cap['solver']} — "
                       f"{cap['limitation']}")
        for entry in state["derived"]:
            self.listing.insert(
                "end", f"(derived {entry.get('source', '')}) "
                       f"{entry['id']} [{entry.get('kind', '?')}] "
                       f"{entry.get('error', '')}")
        last = state["last_result"]
        self.status.config(
            text=(f"Last run: {last['request_id']} "
                  f"{last['status']} {last['frames']} frames "
                  f"hash {str(last['bake_hash'])[:12]}"
                  if last else
                  "No sim run yet. Status labels are the real "
                  "backend capability (Implemented/Partial/Not)."),
            fg=MUTED)

    def run(self):
        request_id = self.request_id.get()
        self.run_job(
            f"Sim {request_id}",
            lambda progress, cancelled: self.c.sim_run(
                request_id, quality="preview", progress=progress,
                cancelled=cancelled))
