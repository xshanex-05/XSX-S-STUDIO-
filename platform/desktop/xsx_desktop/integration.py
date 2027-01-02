"""V1 integration layer for the desktop controller (headless, no Tk).

Wires the production engines (node graph, TimelinePro, audio
workspace, comp stack, asset library, DirectorQC, character
pipeline, sim/VFX) to the *active* project.

Storage is defensive about the canonical Project schema: each
section is written to the canonical field when the installed
``xsx.project.Project`` has one (``node_graph``, ``timeline_pro``,
``bitmap``, ``audio_workspace``, ``comp_stack``, asset-library
refs, ``character``, ``sim`` -- probed via dataclass fields and a
``to_dict()``/``validate()`` round-trip, falling back through
object -> dict -> list forms) AND mirrored into
``project.metadata["v1_integration"]`` so the data persists
through save/reopen on schemas that do not have the field yet.
On read the canonical field wins when it carries content;
otherwise the metadata mirror is used.  Every mutation goes
through ``StudioController._mutate`` so it is undoable and rolls
back on validation failure.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path

from xsx.errors import ValidationError

# section key -> candidate canonical attribute names, in order.
SECTION_FIELDS = {
    "node_graph": ("node_graph", "nodes"),
    "timeline_pro": ("timeline_pro", "pro_timeline"),
    "bitmap": ("bitmap", "bitmap_editor"),
    "audio_workspace": ("audio_workspace",),
    "comp_stack": ("comp_stack", "compositing", "comp"),
    "asset_library": ("asset_library", "asset_refs",
                      "library_refs", "assets_library"),
    "character": ("character_templates", "character",
                  "character_pipeline", "character_template"),
    "sim": ("sim", "sim_vfx", "sim_requests", "simulation"),
}

_QC_ACTIONS = {
    "black_frame": "Check the cel/comp layers at that frame; "
                   "draw or unhide a layer, then re-run QC.",
    "blown_frame": "Lower layer opacity / exposure at that frame.",
    "duplicate_frame": "If not an intentional hold, redraw or "
                       "retime that cel.",
    "flicker": "Compare neighbouring cels; smooth the luminance jump.",
    "frame_size_varies": "Re-export all frames at one resolution.",
    "frame_size_mismatch": "Re-export at the project resolution.",
}


class BackgroundJob:
    """Threaded long operation with honest progress + cancel.

    ``fn(progress, cancelled)`` runs in a thread; ``progress`` is
    called with (done, total, label); ``cancelled()`` returns True
    after :meth:`cancel`.  Cancellation is cooperative: work that
    cannot stop mid-step finishes that step, then stops -- the
    state says ``cancelled`` only when the function actually
    returned/raised after a cancel request."""

    def __init__(self, name, fn):
        self.name = name
        self.state = "running"      # running/done/failed/cancelled
        self.done = 0
        self.total = 0
        self.label = ""
        self.result = None
        self.error = None
        self._cancel = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(fn,), daemon=True)

    def start(self):
        self._thread.start()
        return self

    def cancel(self):
        self._cancel.set()

    @property
    def cancel_requested(self):
        return self._cancel.is_set()

    def join(self, timeout=None):
        self._thread.join(timeout)
        return self.state

    def _progress(self, done, total, label=""):
        self.done, self.total, self.label = done, total, label

    def _run(self, fn):
        try:
            self.result = fn(self._progress, self._cancel.is_set)
            self.state = "cancelled" if self._cancel.is_set() \
                else "done"
        except Exception as exc:  # surfaced, never swallowed
            self.error = str(exc)
            self.state = "cancelled" if self._cancel.is_set() \
                else "failed"

    def status(self):
        return {"name": self.name, "state": self.state,
                "done": self.done, "total": self.total,
                "label": self.label, "error": self.error,
                "result": self.result}


def _jsonable(value):
    return json.loads(json.dumps(value, default=str))


class IntegrationMixin:
    """Controller methods binding V1 panels to the active project."""

    # ------------------------------------------------------ storage
    def _require_project(self):
        if not self.project:
            raise RuntimeError("No project open")
        return self.project

    def _canonical_field(self, key):
        project = self.project
        if project is None or not dataclasses.is_dataclass(project):
            return None
        names = {f.name for f in dataclasses.fields(project)}
        for candidate in SECTION_FIELDS[key]:
            if candidate in names:
                return candidate
        return None

    @staticmethod
    def _value_to_dict(value):
        if value is None:
            return None
        if isinstance(value, dict):
            return copy.deepcopy(value)
        if isinstance(value, (list, tuple)):
            items = []
            for item in value:
                if hasattr(item, "to_dict"):
                    items.append(item.to_dict())
                elif isinstance(item, dict):
                    items.append(copy.deepcopy(item))
                else:
                    items.append({"id": str(item)})
            return {"items": items, "records": items,
                    "requests": items}
        if hasattr(value, "records"):       # AssetLibrary-like
            return {"records": [r.to_dict() if hasattr(r, "to_dict")
                                else dict(r) for r in value.records]}
        if hasattr(value, "to_dict"):
            try:
                return value.to_dict()
            except Exception:
                return None
        return None

    @staticmethod
    def _section_has_content(key, data):
        if not isinstance(data, dict) or not data:
            return False
        probes = {
            "node_graph": ("nodes", "connections"),
            "timeline_pro": ("tracks", "clips", "markers"),
            "bitmap": ("sequence_id", "cels", "layers"),
            "audio_workspace": ("tracks", "sync_points"),
            "comp_stack": ("layers",),
            "asset_library": ("records", "items"),
            "character": ("templates", "name", "rig"),
            "sim": ("requests", "items", "last_result"),
        }[key]
        return any(data.get(p) for p in probes)

    def _section_dict(self, key):
        """Stored dict for a section: canonical field first (when
        it carries content), else the metadata mirror, else None."""
        project = self._require_project()
        mirror = ((project.metadata or {}).get("v1_integration")
                  or {}).get(key)
        if key == "bitmap" and isinstance(mirror, dict) and mirror:
            # Canonical bitmap is a BitmapEditor (pixels); the
            # section dict is the draw-target pointer mirror.
            return copy.deepcopy(mirror)
        field = self._canonical_field(key)
        if field:
            data = self._value_to_dict(getattr(project, field, None))
            if self._section_has_content(key, data):
                return data
        if isinstance(mirror, dict) and mirror:
            return copy.deepcopy(mirror)
        if field:
            data = self._value_to_dict(getattr(project, field, None))
            if data:
                return data
        return None

    def _store_section(self, key, data, canonical_options=()):
        """Persist a section dict: metadata mirror always, plus
        the canonical field when present (first option form that
        survives to_dict()+validate() wins).  Returns which form
        landed: 'canonical:<field>:<type>' or 'metadata'."""
        project = self.project
        data = _jsonable(data)
        meta = project.metadata.setdefault("v1_integration", {})
        meta[key] = copy.deepcopy(data)
        field = self._canonical_field(key)
        if not field:
            return "metadata"
        original = getattr(project, field, None)
        for option in list(canonical_options) + [data]:
            try:
                setattr(project, field, option)
                project.to_dict()
                project.validate()
                return f"canonical:{field}:{type(option).__name__}"
            except Exception:
                setattr(project, field, original)
        return "metadata"

    def section_storage(self):
        """Where each V1 section currently lives (honest label)."""
        out = {}
        for key in SECTION_FIELDS:
            field = self._canonical_field(key)
            mirror = bool(((self.project.metadata or {})
                           .get("v1_integration") or {}).get(key)) \
                if self.project else False
            out[key] = {"canonical_field": field,
                        "metadata_mirror": mirror,
                        "has_content": self._section_has_content(
                            key, self._section_dict(key))
                        if self.project else False}
        return out

    # ------------------------------------------------- status/dirty
    def _mark_saved(self):
        self._saved_state = json.dumps(
            self.project.to_dict(), sort_keys=True, default=str) \
            if self.project else None

    @property
    def is_dirty(self):
        if not self.project:
            return False
        saved = getattr(self, "_saved_state", None)
        if saved is None:
            return True
        return json.dumps(self.project.to_dict(), sort_keys=True,
                          default=str) != saved

    def project_status(self):
        if not self.project:
            return {"open": False}
        project = self.project
        errors = []
        try:
            project.validate()
        except Exception as exc:
            errors.append(str(exc))
        missing = []
        if project.root is not None:
            try:
                missing = [a.id for a in project.missing_assets()]
            except Exception as exc:
                errors.append(str(exc))
        library_missing = []
        try:
            library_missing = [r["id"] for r in
                               self.asset_library_state()["records"]
                               if r["missing"]]
        except Exception:
            pass
        return {"open": True, "name": project.name,
                "dimension": project.dimension,
                "path": str(self.path) if self.path else None,
                "saved": self.path is not None,
                "dirty": self.is_dirty,
                "missing_assets": missing,
                "missing_library_assets": library_missing,
                "errors": errors,
                "assets": len(project.assets),
                "characters": len(project.characters),
                "cel_sequences": len(project.canvas.cels)
                if project.canvas else 0,
                "storage": self.section_storage()}

    def run_background(self, name, fn):
        job = BackgroundJob(name, fn).start()
        self.background_jobs = getattr(self, "background_jobs", [])
        self.background_jobs.append(job)
        return job

    # --------------------------------------------------- node graph
    def _load_node_graph(self):
        from xsx.node_graph import NodeGraph
        data = self._section_dict("node_graph")
        if data and (data.get("nodes") or data.get("connections")):
            return NodeGraph.from_dict(data)
        return NodeGraph(f"{self.project.name} nodes")

    def node_graph_state(self):
        graph = self._load_node_graph()
        nodes = []
        for node_id in sorted(graph._nodes) \
                if hasattr(graph, "_nodes") else []:
            node = graph._node(node_id)
            definition = graph.registry.get(node.type_id)
            nodes.append({
                "id": node_id, "type": node.type_id,
                "params": dict(node.params),
                "position": list(node.position),
                "muted": bool(node.muted),
                "inputs": [s.name for s in definition.inputs],
                "outputs": [s.name for s in definition.outputs]})
        if not nodes:  # fall back to the serialized form
            data = graph.to_dict()
            for entry in data.get("nodes", []):
                definition = graph.registry.get(entry["type_id"])
                nodes.append({
                    "id": entry["node_id"], "type": entry["type_id"],
                    "params": entry.get("params", {}),
                    "position": entry.get("position", [0, 0]),
                    "muted": entry.get("muted", False),
                    "inputs": [s.name for s in definition.inputs],
                    "outputs": [s.name for s in definition.outputs]})
        return {"name": graph.name, "nodes": nodes,
                "connections": [c.to_dict()
                                for c in graph.connections],
                "types": list(graph.registry.type_ids()),
                "issues": [i.to_dict() for i in graph.validate()]}

    def _mutate_graph(self, label, fn):
        def apply():
            graph = self._load_node_graph()
            result = fn(graph)
            self._store_section("node_graph", graph.to_dict(),
                                canonical_options=[graph])
            return result
        return self._mutate(label, apply)

    def add_node(self, type_id, node_id=None, position=None):
        def fn(graph):
            node = graph.add_node(type_id, node_id)
            if position is not None:
                node.position = (float(position[0]),
                                 float(position[1]))
            return node.node_id
        return self._mutate_graph(f"Add node {type_id}", fn)

    def delete_node(self, node_id):
        return self._mutate_graph(
            f"Delete node {node_id}",
            lambda g: g.remove_node(node_id).node_id)

    def connect_nodes(self, from_node, from_socket, to_node,
                      to_socket):
        def fn(graph):
            graph.connect(from_node, from_socket, to_node, to_socket)
            return {"from": f"{from_node}.{from_socket}",
                    "to": f"{to_node}.{to_socket}"}
        return self._mutate_graph("Connect nodes", fn)

    def connect_first_compatible(self, from_node, to_node):
        """Connect the first compatible free socket pair; raises
        with the reason when there is none (panel shortcut)."""
        graph = self._load_node_graph()
        src = graph.registry.get(graph._node(from_node).type_id)
        dst = graph.registry.get(graph._node(to_node).type_id)
        errors = []
        for out in src.outputs:
            for inp in dst.inputs:
                try:
                    return self.connect_nodes(
                        from_node, out.name, to_node, inp.name)
                except Exception as exc:
                    errors.append(str(exc))
        raise ValidationError(
            f"no compatible free socket pair {from_node} -> "
            f"{to_node}: " + ("; ".join(errors[:3]) or "no sockets"))

    def disconnect_nodes(self, from_node, from_socket, to_node,
                         to_socket):
        return self._mutate_graph(
            "Disconnect nodes",
            lambda g: g.disconnect(from_node, from_socket,
                                   to_node, to_socket))

    def set_node_param(self, node_id, key, value):
        if isinstance(value, str):
            for cast in (int, float):
                try:
                    value = cast(value)
                    break
                except ValueError:
                    continue
            else:
                if value.lower() in ("true", "false"):
                    value = value.lower() == "true"
        return self._mutate_graph(
            f"Node {node_id} {key}",
            lambda g: g.set_param(node_id, key, value))

    def move_node(self, node_id, x, y):
        def fn(graph):
            graph._node(node_id).position = (float(x), float(y))
            return node_id
        return self._mutate_graph(f"Move node {node_id}", fn)

    def set_node_muted(self, node_id, muted):
        return self._mutate_graph(
            f"Node {node_id} muted",
            lambda g: g.set_muted(node_id, bool(muted)))

    def evaluate_node_graph(self, time=None):
        """Evaluate the project graph at the playhead (or ``time``).
        Returns outputs + validation issues; evaluation errors are
        reported in ``error`` instead of raised, so panels can show
        them next to the graph."""
        from xsx.node_graph import EvalContext
        graph = self._load_node_graph()
        issues = [i.to_dict() for i in graph.validate()]
        at = self.time if time is None else float(time)
        try:
            result = graph.evaluate(context=EvalContext(
                time=at, frame=int(round(at * self.project.fps)),
                fps=self.project.fps))
            outputs = {nid: dict(vals) for nid, vals
                       in result.outputs.items()}
            self.last_node_outputs = outputs
            return {"ok": True, "time": at, "outputs": outputs,
                    "issues": issues, "error": None}
        except Exception as exc:
            return {"ok": False, "time": at, "outputs": {},
                    "issues": issues, "error": str(exc)}

    # --------------------------------------------------------- draw
    def ensure_draw_target(self):
        """Active cel sequence for the Draw tab, creating the
        canvas/sequence on the project when missing (undoable)."""
        self._require_project()
        sequences = self.cel_sequences()
        if sequences:
            stored = self._section_dict("bitmap") or {}
            seq_id = stored.get("sequence_id")
            if seq_id not in [s["id"] for s in sequences]:
                seq_id = sequences[0]["id"]
            index = min(int(stored.get("cel_index") or 0),
                        len(next(s for s in sequences
                                 if s["id"] == seq_id)
                            ["asset_ids"]) - 1)
            return {"sequence_id": seq_id, "cel_index": index}

        # create_cel_sequence mutates itself; only wrap canvas add.
        if self.project.canvas is None:
            self._mutate("Add 2D canvas", lambda: setattr(
                self.project, "canvas",
                __import__("xsx").Canvas2D(width=1920, height=1080)))
        seq = self.create_cel_sequence(blank_count=1)
        seq_id = seq.id if hasattr(seq, "id") else seq["id"]
        self._mutate("Draw target", lambda: self._store_section(
            "bitmap", {"sequence_id": seq_id, "cel_index": 0}))
        return {"sequence_id": seq_id, "cel_index": 0}

    def set_draw_target(self, sequence_id, cel_index):
        self._cel_asset(sequence_id, cel_index)  # validates
        return self._mutate("Draw target", lambda:
                            self._store_section("bitmap", {
                                "sequence_id": sequence_id,
                                "cel_index": int(cel_index)}))

    def _sync_bitmap_canonical(self, composite, seq_id, index):
        """Mirror the cel composite into the canonical
        ``project.bitmap`` BitmapEditor when that field exists,
        so the canonical bitmap always shows the latest drawing.
        The cel sequence remains the layered source of truth."""
        field = self._canonical_field("bitmap")
        if not field:
            return "metadata"
        from xsx.bitmap_editor import BitmapEditor
        editor = getattr(self.project, field, None)
        if not isinstance(editor, BitmapEditor) \
                or editor.size != composite.size:
            editor = BitmapEditor(composite.width,
                                  composite.height,
                                  name="Bitmap")
        cel = editor.cels[editor.active_cel_index]
        layer = cel.layers[editor.active_layer_index] \
            if cel.layers else editor.add_layer()
        layer.image = composite.copy()
        layer.visible = True
        return self._store_section(
            "bitmap", {"sequence_id": seq_id, "cel_index": index,
                       "width": composite.width,
                       "height": composite.height},
            canonical_options=[editor])

    def bitmap_state(self):
        target = self._section_dict("bitmap") or {}
        field = self._canonical_field("bitmap")
        editor = getattr(self.project, field, None) if field \
            else None
        return {"target": target, "canonical_field": field,
                "editor": ({"width": editor.width,
                            "height": editor.height,
                            "cels": len(editor.cels),
                            "layers": len(editor.layers)}
                           if editor is not None
                           and hasattr(editor, "cels") else None)}

    def draw_stroke_composite(self, points, tool=None, size=None,
                              opacity=None, colour=None,
                              sequence_id=None, cel_index=None):
        """Stroke the active cel and return the *actual composite*
        (PIL image) so the view displays exactly what was drawn,
        plus stroke info.  ``composite`` changes iff pixels did.
        One undo step including the canonical bitmap sync."""
        target = self.ensure_draw_target()
        seq_id = sequence_id or target["sequence_id"]
        index = target["cel_index"] if cel_index is None \
            else cel_index
        before = self.composite_cel(seq_id, index)
        self.begin_transaction("Draw stroke")
        try:
            info = self.apply_stroke(seq_id, index, points,
                                     tool=tool, size=size,
                                     opacity=opacity,
                                     colour=colour)
            plain = self.composite_cel(seq_id, index)
            self._mutate("Bitmap sync", lambda:
                         self._sync_bitmap_canonical(
                             plain, seq_id, index))
        finally:
            self.end_transaction()
        after = self.composite_cel(
            seq_id, index,
            onion=bool(getattr(self, "onion_enabled", False)))
        return {"sequence_id": seq_id, "cel_index": index,
                "stroke": info, "composite": after,
                "changed": before.tobytes() != plain.tobytes(),
                "pixel_hash": hashlib.sha256(
                    plain.tobytes()).hexdigest()}

    def export_draw_png(self, path, sequence_id=None,
                        cel_index=None):
        target = self.ensure_draw_target()
        return self.render_cel_png(
            sequence_id or target["sequence_id"],
            target["cel_index"] if cel_index is None else cel_index,
            path)

    # ------------------------------------------------- timeline pro
    def _load_timeline_pro(self):
        from xsx.timeline_pro import TimelinePro
        data = self._section_dict("timeline_pro")
        if data and (data.get("tracks") or data.get("clips")
                     or data.get("markers")):
            return TimelinePro.from_dict(data)
        return TimelinePro(name=f"{self.project.name} timeline",
                           fps=self.project.fps,
                           duration=self.project.duration)

    def timeline_pro_state(self):
        timeline = self._load_timeline_pro()
        return {"name": timeline.name, "fps": timeline.fps,
                "duration": timeline.duration,
                "tracks": [timeline.tracks[n].to_dict()
                           for n in sorted(timeline.tracks)],
                "clips": [c.to_dict() for c in timeline.clips],
                "markers": [m.to_dict() for m in timeline.markers],
                "sample": timeline.sample(self.time)}

    def _mutate_timeline_pro(self, label, fn):
        def apply():
            timeline = self._load_timeline_pro()
            result = fn(timeline)
            self._store_section("timeline_pro", timeline.to_dict(),
                                canonical_options=[timeline])
            return result
        return self._mutate(label, apply)

    def timeline_pro_add_track(self, name):
        return self._mutate_timeline_pro(
            f"Timeline track {name}",
            lambda t: t.add_track(name).name)

    def timeline_pro_delete_track(self, name):
        return self._mutate_timeline_pro(
            f"Delete track {name}",
            lambda t: t.remove_track(name).name)

    def timeline_pro_add_key(self, track, time, value,
                             interpolation="linear"):
        def fn(timeline):
            if track not in timeline.tracks:
                timeline.add_track(track)
            key = timeline.track(track).add_key(
                float(time), value, interpolation)
            return {"track": track, "time": key.time,
                    "value": key.value}
        return self._mutate_timeline_pro(f"Key {track}", fn)

    def timeline_pro_delete_key(self, track, time):
        return self._mutate_timeline_pro(
            f"Delete key {track}",
            lambda t: t.track(track).delete_key(float(time)).time)

    def timeline_pro_add_clip(self, name, lane, start, duration,
                              source="", **kwargs):
        from xsx.timeline_pro import Clip
        clip = Clip(name=name, lane=lane, start=float(start),
                    duration=float(duration), source=source,
                    **kwargs)
        return self._mutate_timeline_pro(
            f"Clip {name}", lambda t: t.add_clip(clip).name)

    def timeline_pro_move_clip(self, name, start):
        def fn(timeline):
            clip = timeline.clip(name)
            clip.start = max(0.0, float(start))
            clip.__post_init__()
            return {"name": name, "start": clip.start,
                    "end": clip.end}
        return self._mutate_timeline_pro(f"Move clip {name}", fn)

    def timeline_pro_trim_clip(self, name, start_delta=0.0,
                               end_delta=0.0):
        def fn(timeline):
            clip = timeline.clip(name)
            trimmed = clip.trim(float(start_delta),
                                float(end_delta))
            timeline.clips[timeline.clips.index(clip)] = trimmed
            return trimmed.to_dict()
        return self._mutate_timeline_pro(f"Trim clip {name}", fn)

    def timeline_pro_delete_clip(self, name):
        return self._mutate_timeline_pro(
            f"Delete clip {name}",
            lambda t: t.remove_clip(name).name)

    def timeline_pro_add_marker(self, time, name, color="yellow"):
        return self._mutate_timeline_pro(
            f"Marker {name}",
            lambda t: t.add_marker(float(time), name, color).name)

    def timeline_pro_sample(self, time=None):
        timeline = self._load_timeline_pro()
        at = self.time if time is None else float(time)
        return {"time": at, "values": timeline.sample(at),
                "clips": [c.name for c in timeline.clips_at(at)]}

    # ------------------------------------------------ audio workspace
    def _load_audio_workspace(self):
        from xsx.audio_workspace import (AudioWorkspace,
                                         WorkspaceClip,
                                         WorkspaceTrack)
        data = self._section_dict("audio_workspace")
        if data and (data.get("tracks") or data.get("sync_points")):
            return AudioWorkspace.from_dict(data)
        workspace = AudioWorkspace(
            sample_rate=self.project.audio.sample_rate,
            master_gain_db=self.project.audio.master_gain_db,
            fps=self.project.fps)
        rate = workspace.sample_rate
        for track in self.project.audio.tracks:
            ws_track = WorkspaceTrack(
                id=track.id, kind=track.kind,
                gain_db=track.gain_db, pan=track.pan,
                muted=track.muted, solo=track.solo)
            for clip in track.clips:
                ws_track.clips.append(WorkspaceClip(
                    id=clip.id, source=clip.asset_id or clip.id,
                    start_sample=int(clip.start * rate),
                    source_in_sample=int(clip.source_in * rate),
                    source_out_sample=(
                        int((clip.source_in + clip.duration) * rate)
                        if clip.duration else None),
                    gain_db=clip.gain_db, pan=clip.pan,
                    fade_in_samples=int(clip.fade_in * rate),
                    fade_out_samples=int(clip.fade_out * rate),
                    muted=clip.muted))
            workspace.tracks.append(ws_track)
        return workspace

    def audio_workspace_state(self):
        workspace = self._load_audio_workspace()
        state = workspace.to_dict()
        state["audible_tracks"] = [t.id for t in
                                   workspace.audible_tracks()]
        state["end_sample"] = workspace.end_sample()
        state["sync"] = workspace.sync_report()
        return state

    def _sync_audio_to_project(self, workspace):
        """Mirror workspace -> project.audio (the render/export
        model).  Clips whose source is not a project asset stay
        workspace-only and are reported, never silently dropped
        from the workspace itself."""
        asset_ids = {a.id for a in self.project.assets}
        from xsx.audio_workspace import AudioWorkspace
        filtered = AudioWorkspace.from_dict(workspace.to_dict())
        skipped = []
        for track in filtered.tracks:
            kept = []
            for clip in track.clips:
                if clip.source in asset_ids:
                    kept.append(clip)
                else:
                    skipped.append(clip.id)
            track.clips = kept
        if filtered.tracks:
            self.project.audio = filtered.to_audio_spec()
        return skipped

    def _mutate_audio_workspace(self, label, fn):
        def apply():
            workspace = self._load_audio_workspace()
            result = fn(workspace)
            skipped = self._sync_audio_to_project(workspace)
            self._store_section("audio_workspace",
                                workspace.to_dict(),
                                canonical_options=[workspace])
            if isinstance(result, dict):
                result = dict(result, workspace_only_clips=skipped)
            return result
        return self._mutate(label, apply)

    def audio_ws_add_track(self, track_id, kind="music",
                           gain_db=0.0, pan=0.0):
        from xsx.audio_workspace import WorkspaceTrack
        return self._mutate_audio_workspace(
            f"Audio track {track_id}",
            lambda w: w.add_track(WorkspaceTrack(
                id=track_id, kind=kind, gain_db=float(gain_db),
                pan=float(pan))).id)

    def audio_ws_delete_track(self, track_id):
        return self._mutate_audio_workspace(
            f"Delete audio track {track_id}",
            lambda w: w.remove_track(track_id).id)

    def audio_ws_set_track(self, track_id, **changes):
        return self._mutate_audio_workspace(
            f"Audio track {track_id}",
            lambda w: w.update_track(track_id, **changes).to_dict())

    def audio_ws_add_clip(self, track_id, clip_id, source,
                          start=0.0, duration=None, gain_db=0.0,
                          pan=0.0):
        from xsx.audio_workspace import WorkspaceClip
        workspace = self._load_audio_workspace()
        rate = workspace.sample_rate
        clip = WorkspaceClip(
            id=clip_id, source=source,
            start_sample=int(float(start) * rate),
            source_out_sample=(int(float(duration) * rate)
                               if duration else None),
            gain_db=float(gain_db), pan=float(pan))
        return self._mutate_audio_workspace(
            f"Audio clip {clip_id}",
            lambda w: w.add_clip(track_id, clip).id)

    def audio_ws_move_clip(self, track_id, clip_id, start):
        workspace = self._load_audio_workspace()
        sample = int(float(start) * workspace.sample_rate)
        return self._mutate_audio_workspace(
            f"Move audio clip {clip_id}",
            lambda w: w.move_clip(track_id, clip_id, sample).id)

    def audio_ws_set_clip(self, track_id, clip_id, **changes):
        return self._mutate_audio_workspace(
            f"Audio clip {clip_id}",
            lambda w: w.update_clip(track_id, clip_id,
                                    **changes).to_dict())

    def audio_ws_delete_clip(self, track_id, clip_id):
        return self._mutate_audio_workspace(
            f"Delete audio clip {clip_id}",
            lambda w: w.remove_clip(track_id, clip_id).id)

    def audio_ws_set_master(self, gain_db):
        def fn(workspace):
            workspace.master_gain_db = float(gain_db)
            workspace.__post_init__()
            return {"master_gain_db": workspace.master_gain_db}
        return self._mutate_audio_workspace("Master gain", fn)

    def audio_ws_mixdown(self, out_path, progress=None,
                         cancelled=None):
        """Real WAV mixdown of the workspace.  Sources resolve to
        project asset files (embedded audio materialised)."""
        from xsx.audio_workspace import render_mixdown
        workspace = self._load_audio_workspace()
        if not any(t.clips for t in workspace.audible_tracks()):
            raise ValidationError(
                "audio workspace has no audible clips to mix down")
        sources, temps = {}, []
        try:
            for track in workspace.tracks:
                for clip in track.clips:
                    if clip.source in sources:
                        continue
                    try:
                        asset = self.project.asset(clip.source)
                    except Exception:
                        if Path(clip.source).is_file():
                            sources[clip.source] = clip.source
                        continue
                    path, temp = self._asset_file(asset)
                    sources[clip.source] = str(path)
                    if temp:
                        temps.append(temp)
            if progress:
                progress(0, 1, "Mixing down audio workspace")
            if cancelled and cancelled():
                raise ValidationError("mixdown cancelled")
            report = render_mixdown(workspace, out_path,
                                    sources=sources)
            if progress:
                progress(1, 1, "Mixdown done")
            return report.to_dict() if hasattr(report, "to_dict") \
                else {"path": str(out_path),
                      "frames": report.frames,
                      "rendered_clips": report.rendered_clips,
                      "skipped_clips": report.skipped_clips,
                      "warnings": list(report.warnings)}
        finally:
            for temp in temps:
                try:
                    os.unlink(temp)
                except OSError:
                    pass

    # ----------------------------------------------------- comp stack
    def _load_comp_stack(self, resolver=None):
        from xsx.compositing import CompStack
        data = self._section_dict("comp_stack")
        if data and data.get("layers"):
            return CompStack.from_dict(data, resolver=resolver)
        background = (0.05, 0.06, 0.09, 1.0)
        if self.project.canvas and self.project.canvas.background:
            background = tuple(self.project.canvas.background) \
                + (1.0,)
        return CompStack(width=640, height=360,
                         background=background, layers=[])

    def comp_state(self):
        stack = self._load_comp_stack()
        return stack.to_dict()

    def _mutate_comp(self, label, fn):
        def apply():
            stack = self._load_comp_stack()
            result = fn(stack)
            self._store_section("comp_stack", stack.to_dict(),
                                canonical_options=[stack])
            return result
        return self._mutate(label, apply)

    def comp_add_solid_layer(self, layer_id, color="#3366e6",
                             opacity=1.0, blend_mode="normal"):
        from xsx.compositing import CompLayer
        rgba = tuple(c / 255 for c in
                     self._parse_rgba_for_comp(color, opacity))
        layer = CompLayer(id=layer_id, color=rgba,
                          blend_mode=blend_mode, opacity=1.0)
        return self._mutate_comp(
            f"Comp layer {layer_id}",
            lambda s: s.add_layer(layer).id)

    @staticmethod
    def _parse_rgba_for_comp(color, opacity):
        # Local import avoids a controller<->integration cycle.
        from .controller import parse_rgba
        return parse_rgba(color, opacity)

    def comp_add_asset_layer(self, layer_id, asset_id,
                             opacity=1.0, blend_mode="normal",
                             offset=(0, 0)):
        from xsx.compositing import CompLayer
        self.project.asset(asset_id)  # must exist
        layer = CompLayer(id=layer_id, source=asset_id,
                          blend_mode=blend_mode,
                          opacity=float(opacity),
                          offset=tuple(offset))
        return self._mutate_comp(
            f"Comp layer {layer_id}",
            lambda s: s.add_layer(layer).id)

    def comp_add_cel_layer(self, layer_id, sequence_id=None,
                           cel_index=0, **kwargs):
        target = self.ensure_draw_target()
        seq_id = sequence_id or target["sequence_id"]
        _seq, _at, asset = self._cel_asset(seq_id, cel_index)
        return self.comp_add_asset_layer(layer_id, asset.id,
                                         **kwargs)

    def comp_set_layer(self, layer_id, opacity=None,
                       blend_mode=None, visible=None, offset=None,
                       color=None):
        def fn(stack):
            layer = stack.layer(layer_id)
            if opacity is not None:
                layer.opacity = float(opacity)
            if blend_mode is not None:
                layer.blend_mode = blend_mode
            if visible is not None:
                layer.visible = bool(visible)
            if offset is not None:
                layer.offset = tuple(int(v) for v in offset)
            if color is not None:
                layer.color = tuple(
                    c / 255 for c in
                    self._parse_rgba_for_comp(color, 1.0))
            layer.__post_init__()
            return layer.to_dict()
        return self._mutate_comp(f"Comp layer {layer_id}", fn)

    def comp_move_layer(self, layer_id, index):
        return self._mutate_comp(
            f"Move comp layer {layer_id}",
            lambda s: s.move_layer(layer_id, int(index)).id)

    def comp_delete_layer(self, layer_id):
        return self._mutate_comp(
            f"Delete comp layer {layer_id}",
            lambda s: s.remove_layer(layer_id).id)

    def _comp_resolver(self, source, _layer_dict):
        """Pixels for a comp source pass: cel composite first,
        then the asset file, then a plain path."""
        from xsx.compositing import FrameBuffer
        Image, _d, _f = self._pil_module()
        try:
            asset = self.project.asset(source)
        except Exception:
            asset = None
        if asset is not None:
            from .controller import cel_editor_data, \
                composite_editor_data
            data = cel_editor_data(asset)
            if data:
                return FrameBuffer.from_pil(
                    composite_editor_data(data))
            path, temp = self._asset_file(asset)
            try:
                with Image.open(path) as image:
                    return FrameBuffer.from_pil(
                        image.convert("RGBA"))
            finally:
                if temp:
                    try:
                        os.unlink(temp)
                    except OSError:
                        pass
        if Path(source).is_file():
            with Image.open(source) as image:
                return FrameBuffer.from_pil(image.convert("RGBA"))
        raise ValidationError(
            f"comp source {source!r} cannot be resolved: not a "
            "project asset or file (missing asset?)")

    @staticmethod
    def _pil_module():
        from .controller import _pil
        return _pil()

    def render_comp(self, max_width=640):
        """Render the comp stack to a PIL image (preview-scaled
        when wider than ``max_width``; layer offsets scale too)."""
        stack = self._load_comp_stack(resolver=self._comp_resolver)
        if max_width and stack.width > max_width:
            scale = max_width / stack.width
            data = stack.to_dict()
            data["width"] = max(1, round(stack.width * scale))
            data["height"] = max(1, round(stack.height * scale))
            for layer in data["layers"]:
                layer["offset"] = [round(v * scale)
                                   for v in layer["offset"]]
            from xsx.compositing import CompStack
            stack = CompStack.from_dict(
                data, resolver=lambda src, d: self._scaled_frame(
                    src, d, data["width"], data["height"]))
        frame = stack.render()
        return frame.to_pil()

    def _scaled_frame(self, source, layer_dict, width, height):
        from xsx.compositing import FrameBuffer
        frame = self._comp_resolver(source, layer_dict)
        image = frame.to_pil().resize((width, height))
        return FrameBuffer.from_pil(image)

    def export_comp_png(self, path, max_width=None):
        image = self.render_comp(max_width=max_width or 100000)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return str(path)

    # -------------------------------------------------- asset library
    def _library_root(self):
        root = self.project.root if self.project else None
        if root is not None:
            return Path(root)
        return Path(tempfile.gettempdir()) / "xsx-asset-library"

    def _load_asset_library(self):
        from xsx.asset_library import AssetLibrary, AssetRecord
        data = self._section_dict("asset_library") or {}
        records = []
        seen = set()
        for entry in data.get("records") or data.get("items") or []:
            if not isinstance(entry, dict) or "path" not in entry:
                continue
            record = AssetRecord.from_dict(entry)
            if record.id not in seen:
                records.append(record)
                seen.add(record.id)
        # Seed from project assets not yet in the library
        # (skipping ids the user removed from the library).
        mirror = ((self.project.metadata or {})
                  .get("v1_integration") or {}).get(
                      "asset_library") or {}
        removed = set(data.get("removed")
                      or mirror.get("removed") or [])
        root = self._library_root()
        for asset in self.project.assets:
            if asset.id in seen or asset.id in removed:
                continue
            meta = (asset.metadata or {}).get("library") or {}
            records.append(AssetRecord(
                id=asset.id, name=meta.get("name") or asset.id,
                kind=asset.kind if asset.kind in
                ("mesh", "texture", "image", "audio", "video",
                 "rig", "motion", "reference", "font", "other")
                else "other",
                path=asset.path,
                category=meta.get("category") or "Assets",
                tags=meta.get("tags") or [],
                sha256=asset.sha256))
            seen.add(asset.id)
        # global_root-as-list seeds records without touching an
        # on-disk index (see AssetLibrary.__init__).
        return AssetLibrary(root, global_root=records,
                            autosave=False)

    def _store_asset_library(self, library, removed=None):
        records = [r.to_dict() for r in library.records]
        if removed is None:
            removed = (self._section_dict("asset_library")
                       or {}).get("removed") or []
        removed = [r for r in removed
                   if r not in {rec.id for rec in library.records}]
        # Mirror tags/category onto project assets for other tools.
        by_id = {r.id: r for r in library.records}
        for asset in self.project.assets:
            record = by_id.get(asset.id)
            if record is not None:
                asset.metadata["library"] = {
                    "name": record.name,
                    "category": record.category,
                    "tags": list(record.tags)}
        return self._store_section(
            "asset_library",
            {"records": records, "removed": list(removed)},
            canonical_options=[list(library.records)])

    def _mutate_library(self, label, fn):
        def apply():
            library = self._load_asset_library()
            result = fn(library)
            self._store_asset_library(library)
            return result
        return self._mutate(label, apply)

    def _record_dict(self, library, record):
        data = record.to_dict()
        embedded = False
        for asset in self.project.assets:
            if asset.id == record.id:
                meta = asset.metadata or {}
                embedded = bool(meta.get("cel_editor")
                                or meta.get("embedded_b64"))
        data["missing"] = not embedded and \
            not library.resolve(record).is_file()
        data["embedded"] = embedded
        data["resolved_path"] = str(library.resolve(record))
        return data

    def asset_library_state(self, query="", kind=None, tag=None,
                            missing_only=False):
        library = self._load_asset_library()
        tags = [tag] if tag else None
        records = library.search(query or "", kind=kind, tags=tags,
                                 missing_only=missing_only) \
            if hasattr(library, "search") else library.records
        # _ProductionLibrary.search signature differs slightly.
        embedded_ids = {
            a.id for a in self.project.assets
            if (a.metadata or {}).get("cel_editor")
            or (a.metadata or {}).get("embedded_b64")}
        return {"root": str(library.root),
                "records": [self._record_dict(library, r)
                            for r in records],
                "categories": library.categories(),
                "tags": library.tags()
                if hasattr(library, "tags") else {},
                "warnings": [w for w in library.warnings()
                             if w["asset_id"] not in embedded_ids]}

    def asset_library_import(self, source, name=None, tags=(),
                             category=None):
        """Import a file into the library AND the project (copied
        under the project root when saved; registered by absolute
        path with an honest warning when unsaved)."""
        source = Path(source)
        if not source.is_file():
            raise ValidationError(f"asset file not found: {source}")

        def fn(library):
            record = library.import_asset(
                source, name=name, tags=list(tags),
                category=category or "Assets")
            # Register in the project so render/QC can resolve it.
            if record.id not in [a.id for a in self.project.assets]:
                resolved = library.resolve(record)
                root = self.project.root
                if root is not None:
                    try:
                        relative = str(resolved.resolve().relative_to(
                            Path(root).resolve()))
                    except ValueError:
                        relative = os.path.relpath(resolved, root)
                else:
                    relative = source.name
                from xsx import Asset
                kind = record.kind if record.kind in (
                    "mesh", "texture", "image", "audio", "video",
                    "rig", "motion", "reference", "font",
                    "other") else "other"
                self.project.assets.append(Asset(
                    id=record.id, kind=kind, path=relative,
                    sha256=record.sha256,
                    metadata={"library": {
                        "name": record.name,
                        "category": record.category,
                        "tags": list(record.tags)}}))
            return self._record_dict(library, record)
        return self._mutate_library(f"Import {source.name}", fn)

    def asset_library_set_tags(self, asset_id, tags):
        def fn(library):
            record = library.update(asset_id, tags=list(tags))
            return self._record_dict(library, record)
        return self._mutate_library(f"Tags {asset_id}", fn)

    def asset_library_set_category(self, asset_id, category):
        def fn(library):
            record = library.update(asset_id, category=category)
            return self._record_dict(library, record)
        return self._mutate_library(f"Category {asset_id}", fn)

    def asset_library_remove(self, asset_id):
        def apply():
            library = self._load_asset_library()
            record = library.remove(asset_id)
            removed = list((self._section_dict("asset_library")
                            or {}).get("removed") or [])
            if asset_id not in removed:
                removed.append(asset_id)
            self._store_asset_library(library, removed=removed)
            return {"removed": record.id,
                    "project_asset_kept": asset_id in
                    [a.id for a in self.project.assets]}
        return self._mutate(f"Remove asset {asset_id}", apply)

    def asset_library_relink(self, search_dirs):
        def fn(library):
            report = library.relink(
                [str(d) for d in search_dirs])
            # Keep project asset paths in sync for relinked ids.
            root = self.project.root
            for asset_id in report.get("relinked", []):
                record = library.get(asset_id)
                for asset in self.project.assets:
                    if asset.id == asset_id and root is not None:
                        asset.path = os.path.relpath(
                            library.resolve(record), root)
                        asset.sha256 = record.sha256
            return report
        return self._mutate_library("Relink assets", fn)

    def asset_library_thumbnail(self, asset_id, size=128):
        library = self._load_asset_library()
        record = library.get(asset_id)
        if not library.resolve(record).is_file():
            raise ValidationError(
                f"asset {asset_id!r} is missing; relink it before "
                "making a thumbnail")
        path = library.make_thumbnail(asset_id, size=size)

        def fn(lib):
            fresh = lib.get(asset_id)
            fresh.thumbnail = record.thumbnail
            fresh.metadata.update(record.metadata)
            return {"asset_id": asset_id, "thumbnail": str(path),
                    "thumbnail_kind":
                    record.metadata.get("thumbnail_kind")}
        self._mutate_library(f"Thumbnail {asset_id}", fn)
        return {"asset_id": asset_id, "thumbnail": str(path),
                "thumbnail_kind":
                record.metadata.get("thumbnail_kind")}

    # ------------------------------------------------------------ QC
    def _qc_frames(self, frame_paths, generate, progress,
                   cancelled):
        if frame_paths:
            return [str(p) for p in frame_paths], "supplied"
        frames = []
        sequences = self.cel_sequences()
        tmp = Path(tempfile.mkdtemp(prefix="xsx-qc-"))
        if sequences:
            seq = sequences[0]
            count = min(len(seq["asset_ids"]), generate or 24)
            for index in range(count):
                if cancelled and cancelled():
                    raise ValidationError("QC cancelled")
                path = tmp / f"cel_{index:04d}.png"
                self.render_cel_png(seq["id"], index, path)
                frames.append(str(path))
                if progress:
                    progress(index + 1, count,
                             f"QC frame {index + 1}/{count}")
            return frames, f"cel sequence {seq['id']}"
        if self.comp_state().get("layers"):
            path = tmp / "comp_0000.png"
            self.export_comp_png(path)
            return [str(path)], "comp stack"
        count = generate or 8
        from .controller import render_frame_png
        for index in range(count):
            if cancelled and cancelled():
                raise ValidationError("QC cancelled")
            at = self.project.duration * index / max(1, count - 1) \
                if count > 1 else 0.0
            path = tmp / f"frame_{index:04d}.png"
            render_frame_png(self.project, at, path,
                             size=(480, 270))
            frames.append(str(path))
            if progress:
                progress(index + 1, count,
                         f"QC frame {index + 1}/{count}")
        return frames, "viewport render"

    def run_qc(self, frame_paths=None, generate_frames=None,
               progress=None, cancelled=None):
        """DirectorQC on real project frames + shots + audio.
        Returns actionable issues (severity/code/message/action)."""
        from xsx.director_qc import Shot, run_director_qc
        self._require_project()
        frames, source = self._qc_frames(
            frame_paths, generate_frames, progress, cancelled)
        shots = []
        fps = self.project.fps
        for shot in self.project.director.shots:
            shots.append(Shot(
                name=shot.id,
                start_frame=int(round(shot.start * fps)),
                end_frame=max(int(round(shot.start * fps)) + 1,
                              int(round(shot.end * fps))),
                camera=shot.camera_id or "", fps=fps))
        wav_path = None
        for track in self.project.audio.tracks:
            for clip in track.clips:
                if not clip.asset_id:
                    continue
                try:
                    asset = self.project.asset(clip.asset_id)
                except Exception:
                    continue
                if asset.path.lower().endswith(".wav") \
                        and self.project.root is not None \
                        and (self.project.root / asset.path).is_file():
                    wav_path = str(self.project.root / asset.path)
                    break
            if wav_path:
                break
        report = run_director_qc(
            shots=shots or None, frames=frames or None,
            wav_path=wav_path, fps=fps)
        issues = []
        for issue in report.issues:
            entry = issue.to_dict()
            entry["action"] = _QC_ACTIONS.get(
                entry["code"],
                "Inspect the flagged item, fix it, re-run QC.")
            issues.append(entry)
        # Project-level actionable checks DirectorQC cannot see.
        status = self.project_status()
        for asset_id in status["missing_assets"]:
            issues.append({
                "severity": "error", "code": "missing_asset",
                "message": f"project asset {asset_id!r} file is "
                           "missing",
                "action": "Relink it in the Assets tab or remove "
                          "the reference."})
        for error in status["errors"]:
            issues.append({
                "severity": "error", "code": "project_invalid",
                "message": error,
                "action": "Fix the listed reference, then save."})
        result = {"passed": not any(
                      i["severity"] == "error" for i in issues),
                  "frame_source": source,
                  "frames_checked": len(frames),
                  "shots_checked": len(shots),
                  "audio_checked": bool(wav_path),
                  "issues": issues,
                  "summary": report.summary()}
        self.last_qc = result
        return result

    # ------------------------------------------------------ character
    def character_state(self):
        from xsx.character_pipeline import validate_rig
        characters = []
        for character in self.project.characters:
            report = validate_rig(character.rig)
            characters.append({
                "name": character.name,
                "asset_id": character.asset_id,
                "node_id": character.node_id,
                "bones": [b.name for b in character.rig.bones],
                "bone_count": len(character.rig.bones),
                "validation": report.to_dict()})
        stored = self._section_dict("character") or {}
        return {"characters": characters,
                "templates": stored.get("templates")
                or stored.get("items") or []}

    def character_validate(self, name=None):
        state = self.character_state()
        if name is not None:
            for entry in state["characters"]:
                if entry["name"] == name:
                    return entry["validation"]
            raise ValidationError(f"unknown character {name!r}")
        return {c["name"]: c["validation"]
                for c in state["characters"]}

    def character_add_from_template(self, name, kind="humanoid"):
        from xsx.character_pipeline import character_template
        if name in [c.name for c in self.project.characters]:
            raise ValidationError(
                f"character {name!r} already exists")

        def apply():
            template = character_template(kind, name)
            character = template.build(name)
            self.project.characters.append(character)
            stored = self._section_dict("character") or {}
            templates = list(stored.get("templates")
                             or stored.get("items") or [])
            templates.append(template.to_dict())
            from xsx.character_pipeline import CharacterTemplate
            objects = []
            for entry in templates:
                try:
                    objects.append(
                        CharacterTemplate.from_dict(entry))
                except Exception:
                    objects = []
                    break
            self._store_section(
                "character", {"templates": templates},
                canonical_options=[objects] if objects else [])
            return {"name": name, "kind": kind,
                    "bone_count": len(character.rig.bones),
                    "validation": self.character_validate(name)}
        return self._mutate(f"Add character {name}", apply)

    def character_remove(self, name):
        def apply():
            for character in list(self.project.characters):
                if character.name == name:
                    self.project.characters.remove(character)
                    return {"removed": name}
            raise ValidationError(f"unknown character {name!r}")
        return self._mutate(f"Remove character {name}", apply)

    # ------------------------------------------------------------ sim
    def _sim_requests(self):
        from xsx.sim_vfx import SimRequest
        data = self._section_dict("sim") or {}
        requests = []
        for entry in data.get("requests") or data.get("items") or []:
            if isinstance(entry, dict) and "id" in entry:
                requests.append(SimRequest.from_dict(entry))
        mirror = ((self.project.metadata or {})
                  .get("v1_integration") or {}).get("sim") or {}
        return requests, data.get("last_result") \
            or mirror.get("last_result")

    def sim_state(self):
        from xsx.sim_vfx import SimRequest, capability
        requests, last = self._sim_requests()
        entries = []
        for request in requests:
            cap = capability(request.kind, "custom")
            entries.append(dict(
                request.to_dict(), derived=False,
                capability=cap.to_dict(),
                runnable=cap.runnable))
        derived = []
        for spec in self.project.vfx:
            try:
                request = SimRequest.from_vfx_spec(spec)
                derived.append(dict(request.to_dict(),
                                    derived=True,
                                    source="project.vfx"))
            except Exception as exc:
                derived.append({"id": spec.id, "derived": True,
                                "error": str(exc)})
        for body in self.project.physics.bodies:
            try:
                request = SimRequest.from_physics_body(body)
                derived.append(dict(request.to_dict(),
                                    derived=True,
                                    source="project.physics"))
            except Exception as exc:
                derived.append({"id": body.node_id,
                                "derived": True,
                                "error": str(exc)})
        return {"requests": entries, "derived": derived,
                "last_result": last}

    def _store_sim(self, requests, last_result=None):
        data = {"requests": [r.to_dict() for r in requests]}
        if last_result is not None:
            data["last_result"] = last_result
        else:
            _req, last = self._sim_requests()
            if last:
                data["last_result"] = last
        options = []
        try:
            from xsx.project import SimVfxConfig
            options.append(SimVfxConfig(requests=list(requests)))
        except Exception:
            pass
        options.append(list(requests))
        return self._store_section(
            "sim", data, canonical_options=options)

    def sim_add_request(self, request_id, kind="particles",
                        parameters=None, seed=0, start=0.0,
                        end=None, intensity=1.0):
        from xsx.sim_vfx import SimRequest, capability
        request = SimRequest(
            id=request_id, kind=kind,
            parameters=dict(parameters or {}), seed=int(seed),
            start=float(start),
            end=float(end) if end is not None else None,
            intensity=float(intensity))

        def apply():
            requests, _last = self._sim_requests()
            if request.id in [r.id for r in requests]:
                raise ValidationError(
                    f"sim request {request.id!r} already exists")
            requests.append(request)
            self._store_sim(requests)
            cap = capability(kind, "custom")
            return dict(request.to_dict(),
                        capability=cap.to_dict(),
                        runnable=cap.runnable)
        return self._mutate(f"Sim request {request_id}", apply)

    def sim_set_request(self, request_id, **changes):
        from xsx.sim_vfx import SimRequest

        def apply():
            requests, _last = self._sim_requests()
            for index, request in enumerate(requests):
                if request.id == request_id:
                    data = request.to_dict()
                    data.update(changes)
                    requests[index] = SimRequest.from_dict(data)
                    self._store_sim(requests)
                    return requests[index].to_dict()
            raise ValidationError(
                f"unknown sim request {request_id!r}")
        return self._mutate(f"Sim request {request_id}", apply)

    def sim_delete_request(self, request_id):
        def apply():
            requests, _last = self._sim_requests()
            kept = [r for r in requests if r.id != request_id]
            if len(kept) == len(requests):
                raise ValidationError(
                    f"unknown sim request {request_id!r}")
            self._store_sim(kept)
            return {"removed": request_id}
        return self._mutate(f"Delete sim {request_id}", apply)

    def sim_run(self, request_id, out_dir=None, quality="preview",
                progress=None, cancelled=None):
        """Run one request on the custom solver.  Unsupported
        kinds fail loudly with the capability limitation -- never
        a fake preview.  Result summary persists on the project."""
        from xsx.sim_vfx import capability, get_backend
        requests, _last = self._sim_requests()
        request = next((r for r in requests
                        if r.id == request_id), None)
        if request is None:
            raise ValidationError(
                f"unknown sim request {request_id!r}")
        cap = capability(request.kind, "custom")
        if not cap.runnable:
            raise ValidationError(
                f"sim kind {request.kind!r} is {cap.status} on "
                f"the custom backend: {cap.limitation}")
        if progress:
            progress(0, 1, f"Simulating {request_id} "
                           f"({cap.status}: {cap.solver})")
        if cancelled and cancelled():
            raise ValidationError("sim cancelled before start")
        backend = get_backend("custom")
        result = backend.run(
            request, quality=quality, fps=self.project.fps,
            duration=max(0.1, (request.end or
                               min(self.project.duration,
                                   request.start + 1.0))
                         - request.start),
            out_dir=out_dir)
        document = result.document or {}
        frames = document.get("frames") or []
        summary = {
            "request_id": request_id, "kind": request.kind,
            "status": cap.status, "solver": cap.solver,
            "limitation": cap.limitation,
            "executed": result.executed,
            "frames": len(frames),
            "frames_path": result.frames_path,
            "first_frame_keys": sorted(frames[0].keys())
            if frames and isinstance(frames[0], dict) else [],
            "bake_hash": document.get("bake_hash")}
        if progress:
            progress(1, 1, f"Sim {request_id} done: "
                           f"{len(frames)} frames")

        def apply():
            current, _l = self._sim_requests()
            self._store_sim(current, last_result=summary)
            return summary
        return self._mutate(f"Sim run {request_id}", apply)

    # ------------------------------------------- preview integration
    def _augment_preview(self, state):
        """Fold TimelinePro values + node outputs into the preview
        state (errors reported, never hidden)."""
        if not self.project:
            return state
        try:
            state["timeline_pro"] = self.timeline_pro_sample()
        except Exception as exc:
            state["timeline_pro_error"] = str(exc)
        graph = self._section_dict("node_graph")
        if graph and graph.get("nodes"):
            evaluated = self.evaluate_node_graph()
            state["node_outputs"] = evaluated["outputs"]
            if evaluated["error"]:
                state["node_error"] = evaluated["error"]
        return state

    def _apply_timeline_pro_to_items(self, items):
        """TimelinePro tracks named ``<element_id>.x|y|opacity``
        move/fade viewport items at the playhead, so timeline
        edits visibly affect preview (and QC viewport frames)."""
        try:
            values = self._load_timeline_pro().sample(self.time)
        except Exception:
            return items
        if not values or not self.project.canvas:
            return items
        canvas = self.project.canvas
        for item in items:
            element_id = item.get("id")
            for prop, key, scale in (
                    ("x", "x", 1.0 / canvas.width),
                    ("y", "y", 1.0 / canvas.height)):
                value = values.get(f"{element_id}.{prop}")
                if isinstance(value, (int, float)):
                    item[key] = float(value) * scale
            opacity = values.get(f"{element_id}.opacity")
            if isinstance(opacity, (int, float)):
                item["opacity"] = max(0.0, min(1.0,
                                               float(opacity)))
        return items

    def render_preview_png(self, path, size=(640, 360)):
        """Preview frame: viewport (TimelinePro-adjusted items via
        the shared renderer path is approximated by compositing
        the comp stack over the viewport frame when comp layers
        exist)."""
        from .controller import render_frame_png
        render_frame_png(self.project, self.time, path, size=size)
        if self.comp_state().get("layers"):
            Image, _d, _f = self._pil_module()
            base = Image.open(path).convert("RGBA")
            overlay = self.render_comp(max_width=size[0]) \
                .convert("RGBA").resize(size)
            base.alpha_composite(overlay)
            base.save(path)
        return str(path)
