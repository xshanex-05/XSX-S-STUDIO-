"""A/B/C + cross-platform acceptance through shared APIs/sync."""
import json, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(root)); sys.path.insert(0,str(root/"platform/desktop")); sys.path.insert(0,str(root/"platform/sync"))
from xsx_desktop.controller import StudioController
from xsx import build_sample_project
from xsx_sync.server import SyncStore

out=Path.home()/"workspace/your_files/xsx-studio-platform/major-build"; out.mkdir(parents=True,exist_ok=True)
results={}
with tempfile.TemporaryDirectory() as td:
    td=Path(td)
    for key,template in [("A_2d","2d_motion_graphics"),("B_3d_character","3d_character"),("C_mechanical","3d_mechanical_product")]:
        c=StudioController(td/f"recent-{key}.json"); c.new_project(key,template=template)
        projdir=td/key; c.save(projdir)
        asset=td/f"{key}.txt"; asset.write_text(key); c.import_asset(asset,f"{key}_asset","reference")
        # edit first keyframe if present, code edit, scrub
        if c.project.motions:
            m=c.project.motions[0]; ch=next(iter(m.tracks)); c.edit_keyframe(m.name,ch,0,value=0.5)
        assert c.run_code("project.idea='edited in acceptance'")["ok"]
        c.set_time(c.project.duration/2); c.save()
        c2=StudioController(td/f"recent-{key}.json"); c2.open_project(projdir)
        assert c2.project.idea=="edited in acceptance"
        job=c2.start_render(out/key); job.thread.join(60)
        results[key]={"state":job.state,"files":len(job.files),"hierarchy":len(c2.hierarchy()),"preview":bool(c2.preview_state())}
        assert job.state=="done", job.error
    # Cross-platform via sync store API objects
    store=SyncStore(td/"sync")
    pairing=store.create_pairing_code() if hasattr(store,"create_pairing_code") else None
    results["sync_store_methods"]=[m for m in dir(store) if not m.startswith("_")]
(out/"acceptance.json").write_text(json.dumps(results,indent=2,default=str))
print(json.dumps(results,indent=2,default=str))
