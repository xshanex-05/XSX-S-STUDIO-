import tempfile, unittest
from pathlib import Path
from xsx.render import JobPlan, RenderQueue
def plan(**kw):
 d=dict(kind="render",project_name="P",project_hash="h",frames=(1,2),render_spec={"fps":24,"width":10,"height":10},output_paths={1:"f1.png",2:"f2.png"})
 d.update(kw); return JobPlan(**d)
class T(unittest.TestCase):
 def test_fingerprint_changes(self):
  base=plan().cache_key(1)
  for kw in [dict(revision=2),dict(asset_hashes={"a":"x"}),dict(backend_version="2"),dict(scene_state_hash="s"),dict(render_spec={"fps":12,"width":10,"height":10})]:
   self.assertNotEqual(base,plan(**kw).cache_key(1))
 def test_cancel_progress_resume(self):
  with tempfile.TemporaryDirectory() as td:
   q=RenderQueue([plan()],state_path=Path(td)/"s.json",root=td); seen=[]
   r=q.execute(lambda p,f,o:b"x",should_cancel=lambda: bool(seen),on_progress=seen.append)
   self.assertEqual(r["completed"],1); self.assertTrue(list(r["jobs"].values())[0]["cancelled"])
   r2=RenderQueue([plan()],state_path=Path(td)/"s.json",root=td).execute(lambda p,f,o:b"y")
   self.assertEqual((r2["skipped"],r2["completed"]),(1,1))
if __name__=="__main__": unittest.main()
