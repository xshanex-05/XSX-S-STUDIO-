"""XSX Studio native desktop frontend (Tkinter, packaged for Windows)."""
from __future__ import annotations
import json, tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from .controller import StudioController

class StudioApp(tk.Tk):
    def __init__(self):
        super().__init__(); self.title("XSX Studio"); self.geometry("1280x800"); self.configure(bg="#141824")
        self.c=StudioController(); self._build(); self.new_project("2d_motion_graphics")
        self.update_idletasks()
        try:
            self.main.sash_place(0,240,0); self.main.sash_place(1,880,0)
        except Exception: pass
    def _build(self):
        style=ttk.Style(self); style.theme_use("clam")
        bar=tk.Frame(self,bg="#1c2233"); bar.pack(fill="x")
        for label,cmd in [("New",lambda:self.new_project()),("Open",self.open),("Save",self.save),("Save As",self.save_as),("Import Asset",self.import_asset),("Render",self.render),("Blender",self.blender)]:
            tk.Button(bar,text=label,command=cmd,bg="#2a3350",fg="white",relief="flat",padx=10,pady=6).pack(side="left",padx=3,pady=4)
        self.status=tk.Label(bar,text="",bg="#1c2233",fg="#9fd8ff"); self.status.pack(side="right",padx=8)
        main=tk.PanedWindow(self,orient="horizontal",bg="#141824"); main.pack(fill="both",expand=True); self.main=main
        left=tk.Frame(main,bg="#1c2233",width=240); center=tk.Frame(main,bg="#141824"); right=tk.Frame(main,bg="#1c2233",width=300)
        main.add(left); main.add(center); main.add(right)
        tk.Label(left,text="Project Home / Hierarchy",fg="white",bg="#1c2233").pack(anchor="w",padx=8,pady=6)
        self.tree=ttk.Treeview(left,show="tree"); self.tree.pack(fill="both",expand=True); self.tree.bind("<<TreeviewSelect>>",self.on_select)
        self.recent=tk.Listbox(left,height=6); self.recent.pack(fill="x")
        tk.Label(center,text="Viewport — live project preview",fg="white",bg="#141824").pack(anchor="w",padx=8,pady=6)
        self.canvas=tk.Canvas(center,bg="#0d1019",highlightthickness=0); self.canvas.pack(fill="both",expand=True)
        controls=tk.Frame(center,bg="#141824"); controls.pack(fill="x")
        tk.Button(controls,text="Play/Pause",command=self.toggle).pack(side="left")
        self.scrub=tk.Scale(controls,from_=0,to=100,orient="horizontal",command=lambda v:self.set_time(float(v)/100*self.c.project.duration)); self.scrub.pack(side="left",fill="x",expand=True)
        self.time_label=tk.Label(controls,text="0.00s",fg="white",bg="#141824"); self.time_label.pack(side="right")
        tk.Label(right,text="Properties / Timeline / Code",fg="white",bg="#1c2233").pack(anchor="w",padx=8,pady=6)
        self.props=tk.Text(right,height=12,bg="#111625",fg="#dbe7ff"); self.props.pack(fill="x")
        tk.Label(right,text="Python animation code (project, xsx available)",fg="#9fd8ff",bg="#1c2233").pack(anchor="w",padx=8)
        self.code=tk.Text(right,height=10,bg="#0d1019",fg="#b6ffb6"); self.code.insert("1.0","# project.duration = 4\n"); self.code.pack(fill="both",expand=True)
        tk.Button(right,text="Run Code",command=self.run_code).pack(fill="x")
        self.jobs=tk.Label(right,text="Render queue: idle",fg="white",bg="#1c2233",wraplength=280,justify="left"); self.jobs.pack(fill="x",pady=6)
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for kind,name in self.c.hierarchy(): self.tree.insert("","end",text=f"{kind}: {name}",values=(kind,name))
        self.recent.delete(0,"end")
        for r in self.c.recent(): self.recent.insert("end",r)
        self.draw(); deps=self.c.dependency_report(); self.status.config(text=f"{self.c.project.name} • {self.c.project.dimension} • Blender {'ready' if deps['blender']['available'] else 'not found'}")
    def draw(self):
        cv=self.canvas; cv.delete("all"); w=max(cv.winfo_width(),600); h=max(cv.winfo_height(),400)
        state=self.c.preview_state(); pose=state.get("pose",{})
        cv.create_text(16,16,anchor="nw",fill="white",text=f"{self.c.project.name}  t={self.c.time:.2f}s",font=("Segoe UI",16,"bold"))
        # Real project geometry: resolved 2D elements / 3D nodes+bones.
        for it in self.c.viewport_items():
            fill="#%02x%02x%02x"%tuple(int(max(0,min(1,c))*255) for c in it["fill"])
            if it["kind"]=="bone":
                (x1,y1),(x2,y2)=it["points"]
                cv.create_line(x1*w,y1*h,x2*w,y2*h,fill=fill,width=3)
            elif it["kind"]=="polygon" and it["points"]:
                cv.create_polygon([v for x,y in it["points"] for v in (x*w,y*h)],fill=fill)
            elif it["kind"]=="circle":
                cv.create_oval(it["x"]*w,it["y"]*h,(it["x"]+it["w"])*w,(it["y"]+it["h"])*h,fill=fill,outline="")
            elif it["kind"] in ("rect","node"):
                cv.create_rectangle(it["x"]*w,it["y"]*h,(it["x"]+it["w"])*w,(it["y"]+it["h"])*h,fill=fill,outline="")
            if it.get("text"):
                cv.create_text(it["x"]*w,it["y"]*h,anchor="nw",fill=fill,text=it["text"],font=("Segoe UI",11,"bold"))
        cv.create_text(16,h-70,anchor="nw",fill="#9fd8ff",text=json.dumps(pose,default=str)[:500],width=w-32)
        self.time_label.config(text=f"{self.c.time:.2f}s")
    def new_project(self,template=None):
        name=simpledialog.askstring("New Project","Project name",initialvalue="Untitled Animation") if template is None else "Untitled Animation"
        if name: self.c.new_project(name,template=template or "2d_motion_graphics"); self.refresh()
    def open(self):
        p=filedialog.askdirectory() or filedialog.askopenfilename(filetypes=[("XSX Project","*.xsx.json")])
        if p: self.c.open_project(p); self.refresh()
    def save(self):
        try: self.c.save(self.c.path or filedialog.askdirectory()); self.refresh()
        except Exception as e: messagebox.showerror("Save",str(e))
    def save_as(self):
        p=filedialog.askdirectory()
        if p: self.c.save_as(p); self.refresh()
    def import_asset(self):
        p=filedialog.askopenfilename()
        if p:
            try: self.c.import_asset(p); self.refresh()
            except Exception as e: messagebox.showerror("Import",str(e))
    def on_select(self,_):
        item=self.tree.selection()
        if item:
            text=self.tree.item(item[0],"text"); kind,name=text.split(": ",1)
            self.props.delete("1.0","end"); self.props.insert("1.0",json.dumps(self.c.select(kind,name),default=str,indent=2)[:4000])
    def set_time(self,t): self.c.set_time(t); self.draw()
    def toggle(self):
        self.c.playing=not self.c.playing
        if self.c.playing: self._tick()
    def _tick(self):
        if not self.c.playing: return
        t=self.c.time+1/max(self.c.project.fps,1)
        if t>self.c.project.duration: t=0
        self.scrub.set(t/self.c.project.duration*100); self.set_time(t); self.after(int(1000/self.c.project.fps),self._tick)
    def run_code(self):
        r=self.c.run_code(self.code.get("1.0","end"))
        self.props.delete("1.0","end"); self.props.insert("1.0",json.dumps(r,default=str,indent=2)[:4000]); self.draw()
    def render(self):
        job=self.c.start_render(); self._poll(job)
    def _poll(self,job):
        self.jobs.config(text=f"Render: {job.state} {job.progress}% {job.error or ''} files={len(job.files)}")
        if job.state in ("queued","running","cancelling"): self.after(300,lambda:self._poll(job))
    def blender(self):
        try: messagebox.showinfo("Blender",str(self.c.blender.launch()))
        except Exception as e: messagebox.showerror("Blender",str(e))

def main(): StudioApp().mainloop()
if __name__=="__main__": main()
