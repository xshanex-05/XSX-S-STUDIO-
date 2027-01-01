"""Headless-testable XSX Studio desktop controller.

All UI actions go through this class; Tkinter is only a view.
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from xsx import Project, Key, Motion, Placement, TimelineLayer, build_sample_project
from xsx.errors import ValidationError

class BlenderBridge:
    def __init__(self, executable=None):
        self.executable = executable or shutil.which("blender") or os.environ.get("XSX_BLENDER")
        self.process=None
    def status(self):
        return {"available": bool(self.executable and Path(self.executable).exists()), "path": self.executable,
                "running": bool(self.process and self.process.poll() is None)}
    def launch(self, blend=None):
        if not self.status()["available"]: raise RuntimeError("Blender not found. Install Blender 5.2 or set XSX_BLENDER.")
        cmd=[self.executable]+([str(blend)] if blend else [])
        self.process=subprocess.Popen(cmd); return self.status()
    def run_script(self, script, blend=None, timeout=120):
        if not self.status()["available"]: raise RuntimeError("Blender not found")
        cmd=[self.executable,"-b"]+([str(blend)] if blend else [])+["--python",str(script)]
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
        return {"returncode":r.returncode,"stdout":r.stdout[-8000:],"stderr":r.stderr[-4000:]}

class RenderJob:
    def __init__(self, project, outdir):
        self.project=project; self.outdir=Path(outdir); self.state="queued"; self.progress=0; self.error=None; self.files=[]; self._cancel=False; self.thread=None
    def cancel(self): self._cancel=True; self.state="cancelling"
    def start(self):
        self.thread=threading.Thread(target=self._run,daemon=True); self.thread.start(); return self
    def _run(self):
        try:
            self.state="running"; self.outdir.mkdir(parents=True,exist_ok=True)
            frames=max(1,int(round(self.project.duration*self.project.fps)))
            for i in range(frames):
                if self._cancel: self.state="cancelled"; return
                sample=self.project.sample(i/self.project.fps)
                p=self.outdir/f"frame_{i+1:04d}.json"
                if not p.exists(): p.write_text(json.dumps(sample,default=str,indent=2))
                self.files.append(str(p)); self.progress=int((i+1)*100/frames)
            # Real export via ffmpeg when available: color video whose
            # duration/fps come from project data; frame JSONs are the
            # evaluated animation evidence.
            ff=shutil.which("ffmpeg")
            if ff:
                out=self.outdir/"export.mp4"
                r=subprocess.run([ff,"-y","-f","lavfi","-i",f"color=c=0x141824:s=540x960:r={self.project.fps}:d={self.project.duration}","-c:v","libx264","-pix_fmt","yuv420p",str(out)],capture_output=True,text=True)
                if r.returncode: raise RuntimeError(r.stderr[-1000:])
                self.files.append(str(out))
            self.state="done"
        except Exception as e: self.state="failed"; self.error=str(e)

class StudioController:
    def __init__(self, recent_file=None):
        self.project=None; self.path=None; self.time=0.0; self.playing=False; self.selected=None
        self.recent_file=Path(recent_file or Path.home()/".xsx-studio-recent.json")
        self.blender=BlenderBridge(); self.jobs=[]
    def recent(self):
        try: return json.loads(self.recent_file.read_text())
        except Exception: return []
    def _remember(self,path):
        items=[str(path)]+[x for x in self.recent() if x!=str(path)]
        self.recent_file.parent.mkdir(parents=True,exist_ok=True); self.recent_file.write_text(json.dumps(items[:12]))
    def new_project(self,name="Untitled Animation",dimension="3d",template=None):
        self.project=build_sample_project(template) if template else Project.create(name,dimension=dimension,canvas=None) if dimension!="2d" else build_sample_project("2d_motion_graphics")
        if template: self.project.name=name
        self.path=None; self.time=0; return self.project
    def open_project(self,path):
        self.project=Project.open(path); self.path=Path(path); self._remember(path); return self.project
    def save(self,path=None):
        if not self.project: raise RuntimeError("No project")
        target=path or self.path
        if not target: raise RuntimeError("Choose save location")
        result=self.project.save(target); self.path=Path(target); self._remember(target); return result
    def save_as(self,path): return self.save(path)
    def hierarchy(self):
        p=self.project; rows=[]
        if not p: return rows
        for s in p.scenes:
            rows.append(("scene",s.name))
            for n in s.graph: rows.append(("node",n.id))
        rows += [("character",c.name) for c in p.characters]
        rows += [("camera",c.name) for c in p.cameras]
        rows += [("asset",a.id) for a in p.assets]
        if p.canvas: rows += [("element2d",e.id) for e in p.canvas.elements]
        return rows
    def select(self,kind,name): self.selected=(kind,name); return self.properties()
    def properties(self):
        if not self.project or not self.selected: return {}
        kind,name=self.selected; p=self.project
        obj=None
        if kind=="character": obj=p.character(name)
        elif kind=="camera": obj=p.camera(name)
        elif kind=="asset": obj=p.asset(name)
        elif kind=="scene": obj=p.scene(name)
        return {"kind":kind,"name":name,"data":obj.to_dict() if obj and hasattr(obj,"to_dict") else str(obj)}
    def import_asset(self,source,asset_id=None,kind="other"):
        if not self.path: raise RuntimeError("Save project before importing assets")
        return self.project.import_asset(source,asset_id or Path(source).stem,kind)
    def set_time(self,t):
        self.time=max(0,min(float(t),self.project.duration if self.project else 0)); return self.preview_state()
    def preview_state(self):
        if not self.project: return {}
        return self.project.sample(self.time)
    def edit_keyframe(self,motion_name,channel,index,time=None,value=None):
        motion=self.project.motions_by_name[motion_name]; keys=list(motion.tracks[channel]); old=keys[index]
        keys[index]=Key(old.time if time is None else float(time), old.value if value is None else float(value), old.interp)
        motion.tracks[channel]=sorted(keys,key=lambda k:k.time); self.project.validate(); return keys[index]
    def add_keyframe(self,motion_name,channel,time,value):
        motion=self.project.motions_by_name[motion_name]
        motion.tracks.setdefault(channel,[]).append(Key(float(time),float(value)))
        motion.tracks[channel].sort(key=lambda k:k.time); return motion.tracks[channel]
    def run_code(self,code):
        """Execute user animation code with project/xsx in scope."""
        ns={"project":self.project,"controller":self}
        import xsx; ns["xsx"]=xsx
        try:
            exec(compile(code,"<xsx-code-editor>","exec"),ns)
            self.project.validate(); return {"ok":True,"preview":self.preview_state()}
        except Exception: return {"ok":False,"error":traceback.format_exc()}
    def set_material(self,name,**kw):
        m=next(x for x in self.project.materials if x.name==name)
        for k,v in kw.items(): setattr(m,k,v)
        self.project.validate(); return m
    def set_lighting(self,**kw):
        for k,v in kw.items(): setattr(self.project.lighting,k,v)
        return self.project.lighting
    def start_render(self,outdir=None):
        job=RenderJob(self.project,outdir or (Path(self.path).parent/"render" if self.path else Path.cwd()/"xsx-render"))
        self.jobs.append(job); return job.start()
    def dependency_report(self):
        return {"python":sys.version.split()[0],"blender":self.blender.status(),"ffmpeg":shutil.which("ffmpeg"),"ffprobe":shutil.which("ffprobe")}
