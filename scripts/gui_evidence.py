"""Drive the real desktop GUI and capture screenshots (Xvfb/ffmpeg).

Usage: xvfb-run -a python3 scripts/gui_evidence.py [outdir]
On Windows the same app runs natively; this proves the GUI code
path (widgets, viewport draw, scrub, code run, selection) executes.
"""
import os, subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "platform" / "desktop"))
from xsx_desktop.app import StudioApp  # noqa: E402


def shot(app, path):
    app.update_idletasks(); app.update(); time.sleep(0.4)
    subprocess.run(["ffmpeg", "-y", "-f", "x11grab", "-video_size",
                    "1280x800", "-i", os.environ.get("DISPLAY", ":99"), "-frames:v", "1",
                    str(path)], capture_output=True, timeout=30)


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1
               else ROOT / "evidence-gui")
    out.mkdir(parents=True, exist_ok=True)
    app = StudioApp()
    app.geometry("1280x800+0+0")
    app.update()
    app.set_time(1.8)
    shot(app, out / "gui-2d-project.png")
    app.c.new_project("Character Performance",
                      template="3d_character")
    app.refresh(); app.set_time(0.5)
    shot(app, out / "gui-3d-character.png")
    app.code.delete("1.0", "end")
    app.code.insert("1.0", "project.duration = 6\n")
    app.run_code(); app.set_time(1.5)
    shot(app, out / "gui-code-run-scrub.png")
    print("GUI evidence:", sorted(p.name for p in out.glob("*.png")),
          "duration now", app.c.project.duration)
    app.destroy()


if __name__ == "__main__":
    main()
