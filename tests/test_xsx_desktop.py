import sys, tempfile, unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(root)); sys.path.insert(0,str(root/"platform/desktop"))
from xsx_desktop.controller import StudioController
class DesktopTests(unittest.TestCase):
 def test_workflow(self):
  with tempfile.TemporaryDirectory() as td:
   c=StudioController(Path(td)/"recent.json"); c.new_project("T",template="2d_motion_graphics"); c.save(Path(td)/"p")
   a=Path(td)/"a.txt"; a.write_text("x"); c.import_asset(a,"a","reference")
   m=c.project.motions[0]; ch=next(iter(m.tracks)); c.edit_keyframe(m.name,ch,0,value=.25)
   self.assertTrue(c.run_code("project.idea='code'")["ok"]); c.set_time(1); c.save()
   c2=StudioController(Path(td)/"recent.json"); c2.open_project(Path(td)/"p"); self.assertEqual(c2.project.idea,"code")
   job=c2.start_render(Path(td)/"render"); job.thread.join(30); self.assertEqual(job.state,"done")
 def test_blender_missing_honest(self):
  c=StudioController(); self.assertIn("available",c.blender.status())
if __name__=="__main__": unittest.main()
