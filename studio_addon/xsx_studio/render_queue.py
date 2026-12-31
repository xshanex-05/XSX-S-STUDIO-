"""Render queue: jobs in scene properties, preview/final Cycles
settings, resume-by-skipping-existing-frames, ffmpeg export + ffprobe
verification."""
import glob
import json
import os
import subprocess

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator


def frame_path(job, frame):
    return os.path.join(bpy.path.abspath(job.output_dir),
                        "%s_%04d.png" % (job.name, frame))


def apply_job_settings(scene, job):
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = job.samples
    scene.cycles.use_denoising = job.kind == 'FINAL'
    scene.cycles.device = 'CPU'
    scene.render.resolution_x = job.resolution_x
    scene.render.resolution_y = job.resolution_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.film_transparent = False
    scene.frame_start = min(scene.frame_start, job.frame_start)
    scene.frame_end = max(scene.frame_end, job.frame_end)


def run_job(context, job, resume=True):
    """Render a job's frames, skipping existing files when resuming."""
    scene = context.scene
    if not job.output_dir:
        raise ValueError("job %r has no output_dir" % job.name)
    os.makedirs(bpy.path.abspath(job.output_dir), exist_ok=True)
    apply_job_settings(scene, job)
    rendered = skipped = 0
    for frame in range(job.frame_start, job.frame_end + 1):
        path = frame_path(job, frame)
        if resume and os.path.exists(path) and os.path.getsize(path) > 0:
            skipped += 1
            continue
        scene.frame_set(frame)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        rendered += 1
    job.rendered, job.skipped = rendered, skipped
    job.status = "done rendered=%d skipped=%d" % (rendered, skipped)
    scene.xsx.last_render_summary = "%s: %s" % (job.name, job.status)
    return rendered, skipped


def export_mp4(job, fps, export_path):
    """ffmpeg PNG sequence -> H.264 mp4, verified with ffprobe."""
    pattern = os.path.join(bpy.path.abspath(job.output_dir),
                           job.name + "_%04d.png")
    frames = sorted(glob.glob(os.path.join(
        bpy.path.abspath(job.output_dir), job.name + "_*.png")))
    if not frames:
        raise ValueError("no frames for job %r in %s"
                         % (job.name, job.output_dir))
    os.makedirs(os.path.dirname(os.path.abspath(export_path)) or ".",
                exist_ok=True)
    cmd = ["ffmpeg", "-y", "-framerate", str(fps),
           "-start_number", str(job.frame_start), "-i", pattern,
           "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-r", str(fps), export_path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed: %s" % proc.stderr[-1500:])
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height,r_frame_rate,"
         "nb_frames,duration", "-of", "json", export_path],
        capture_output=True, text=True)
    if probe.returncode != 0:
        raise RuntimeError("ffprobe failed: %s" % probe.stderr[-800:])
    info = json.loads(probe.stdout)
    stream = (info.get("streams") or [{}])[0]
    return {"path": export_path, "frames_on_disk": len(frames),
            "stream": stream}


def _job(context, index):
    jobs = context.scene.xsx.jobs
    index = context.scene.xsx.job_index if index < 0 else index
    return jobs[index] if 0 <= index < len(jobs) else None


class XSX_OT_add_render_job(Operator):
    bl_idname = "xsx.add_render_job"
    bl_label = "Add Render Job"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name="Name", default="preview")
    kind: EnumProperty(name="Kind", items=[
        ('PREVIEW', "Preview", ""), ('FINAL', "Final", "")], default='PREVIEW')
    frame_start: IntProperty(name="Start", default=1, min=1)
    frame_end: IntProperty(name="End", default=12, min=1)
    resolution_x: IntProperty(name="Width", default=270, min=16)
    resolution_y: IntProperty(name="Height", default=480, min=16)
    samples: IntProperty(name="Samples", default=4, min=1)
    output_dir: StringProperty(name="Output Dir", subtype='DIR_PATH')

    def execute(self, context):
        job = context.scene.xsx.jobs.add()
        job.name, job.kind = self.name, self.kind
        job.frame_start, job.frame_end = self.frame_start, self.frame_end
        job.resolution_x, job.resolution_y = self.resolution_x, self.resolution_y
        job.samples = self.samples
        job.output_dir = self.output_dir
        job.status = "queued"
        context.scene.xsx.job_index = len(context.scene.xsx.jobs) - 1
        return {'FINISHED'}


class XSX_OT_run_render_job(Operator):
    bl_idname = "xsx.run_render_job"
    bl_label = "Run Render Job (resume)"
    bl_options = {'REGISTER'}
    index: IntProperty(name="Job Index", default=-1)
    resume: EnumProperty(name="Existing Frames", items=[
        ('SKIP', "Skip (resume)", ""), ('OVERWRITE', "Re-render", "")],
        default='SKIP')

    def execute(self, context):
        job = _job(context, self.index)
        if job is None:
            self.report({'ERROR'}, "No render job selected")
            return {'CANCELLED'}
        try:
            rendered, skipped = run_job(context, job,
                                        resume=self.resume == 'SKIP')
        except Exception as exc:
            job.status = "error: %s" % exc
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, "Job %s rendered=%d skipped=%d"
                    % (job.name, rendered, skipped))
        return {'FINISHED'}


class XSX_OT_run_render_queue(Operator):
    bl_idname = "xsx.run_render_queue"
    bl_label = "Run Whole Render Queue"
    bl_options = {'REGISTER'}

    def execute(self, context):
        done = 0
        for job in context.scene.xsx.jobs:
            try:
                run_job(context, job, resume=True)
                done += 1
            except Exception as exc:
                job.status = "error: %s" % exc
        self.report({'INFO'}, "Render queue: %d/%d job(s) done"
                    % (done, len(context.scene.xsx.jobs)))
        return {'FINISHED'} if done else {'CANCELLED'}


class XSX_OT_remove_render_job(Operator):
    bl_idname = "xsx.remove_render_job"
    bl_label = "Remove Render Job"
    bl_options = {'REGISTER', 'UNDO'}
    index: IntProperty(name="Job Index", default=-1)

    def execute(self, context):
        jobs = context.scene.xsx.jobs
        index = context.scene.xsx.job_index if self.index < 0 else self.index
        if not (0 <= index < len(jobs)):
            return {'CANCELLED'}
        jobs.remove(index)
        context.scene.xsx.job_index = max(0, min(context.scene.xsx.job_index,
                                                 len(jobs) - 1))
        return {'FINISHED'}


class XSX_OT_export_mp4(Operator):
    bl_idname = "xsx.export_mp4"
    bl_label = "Export MP4 (ffmpeg + ffprobe)"
    bl_options = {'REGISTER'}
    index: IntProperty(name="Job Index", default=-1)
    export_path: StringProperty(name="MP4 Path", subtype='FILE_PATH')

    def execute(self, context):
        job = _job(context, self.index)
        path = self.export_path or context.scene.xsx.export_path
        if job is None or not path:
            self.report({'ERROR'}, "Select a job and set the MP4 path")
            return {'CANCELLED'}
        fps = context.scene.render.fps / context.scene.render.fps_base
        try:
            result = export_mp4(job, fps, bpy.path.abspath(path))
        except Exception as exc:
            context.scene.xsx.export_status = "error: %s" % exc
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        stream = result["stream"]
        context.scene.xsx.export_path = path
        context.scene.xsx.export_status = (
            "ok %s %sx%s frames=%s duration=%s" % (
                stream.get("codec_name"), stream.get("width"),
                stream.get("height"), stream.get("nb_frames"),
                stream.get("duration")))
        self.report({'INFO'}, "Exported %s (%s)"
                    % (path, context.scene.xsx.export_status))
        return {'FINISHED'}


class XSX_OT_preview_render(Operator):
    bl_idname = "xsx.preview_render"
    bl_label = "Preview Render (current frame)"
    bl_options = {'REGISTER'}
    filepath: StringProperty(name="PNG Path", subtype='FILE_PATH')
    resolution_x: IntProperty(name="Width", default=360, min=16)
    resolution_y: IntProperty(name="Height", default=640, min=16)
    samples: IntProperty(name="Samples", default=4, min=1)

    def execute(self, context):
        scene = context.scene
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = self.samples
        scene.cycles.device = 'CPU'
        scene.render.resolution_x = self.resolution_x
        scene.render.resolution_y = self.resolution_y
        scene.render.resolution_percentage = 100
        if self.filepath:
            os.makedirs(os.path.dirname(
                os.path.abspath(bpy.path.abspath(self.filepath))), exist_ok=True)
            scene.render.filepath = bpy.path.abspath(self.filepath)
        bpy.ops.render.render(write_still=bool(self.filepath))
        return {'FINISHED'}


CLASSES = (XSX_OT_add_render_job, XSX_OT_run_render_job,
           XSX_OT_run_render_queue, XSX_OT_remove_render_job,
           XSX_OT_export_mp4, XSX_OT_preview_render)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
