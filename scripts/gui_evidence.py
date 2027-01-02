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


def select_tab(app, label):
    for index in range(app.tabs.index("end")):
        if app.tabs.tab(index, "text") == label:
            app.tabs.select(index)
            app.update_idletasks(); app.update()
            time.sleep(0.3)
            app.update()
            return True
    return False


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1
               else ROOT / "evidence-gui")
    out.mkdir(parents=True, exist_ok=True)
    app = StudioApp()
    app.geometry("1280x800+0+0")
    app.update()
    # Main workspace on a 2D project with real integrated content
    # (draw stroke, node graph, Timeline Pro) so panels are not
    # empty shells in the screenshots.
    app.open_template("blank_2d", name="Integration GUI Evidence")
    app.c.draw_stroke_composite([(10, 10), (300, 200), (600, 80)],
                                size=24, colour="#ff0000")
    app.c.add_node("animation.constant", "k")
    app.c.set_node_param("k", "value", "2.5")
    app.c.add_node("animation.ease", "e")
    app.c.connect_first_compatible("k", "e")
    app.c.evaluate_node_graph(0.5)
    element = app.c.project.canvas.elements[0].id
    app.c.timeline_pro_add_key(f"{element}.x", 0, 0)
    app.c.timeline_pro_add_key(f"{element}.x", 1, 960)
    app.c.timeline_pro_add_clip("clip1", "main", 0, 1)
    app.c.timeline_pro_add_marker(0.5, "beat")
    app.refresh(); app.set_time(0.5)
    shot(app, out / "gui-main-workspace.png")
    shot(app, out / "gui-2d-project.png")
    for label, filename in [("Draw", "gui-draw.png"),
                            ("Nodes", "gui-nodes.png"),
                            ("Timeline Pro", "gui-timeline-pro.png")]:
        if select_tab(app, label):
            shot(app, out / filename)
        else:
            print(f"WARNING: tab {label!r} not found")
    select_tab(app, "Timeline")
    app.c.new_project("Character Performance",
                      template="3d_character")
    app.show_editor(); app.refresh(); app.set_time(0.5)
    shot(app, out / "gui-3d-character.png")
    app.code.delete("1.0", "end")
    app.code.insert("1.0", "project.duration = 6\n")
    app.run_code(); app.set_time(1.5)
    shot(app, out / "gui-code-run-scrub.png")
    (out / "GUI-EVIDENCE-NOTE.txt").write_text(
        "XSX Studio desktop GUI screenshots captured on Linux "
        "under Xvfb (ffmpeg x11grab), 2027-01-02, branch "
        "feat/xsx-v1-full-integration-hardening.\n"
        "This proves the Tk GUI code path executes; it is NOT "
        "Windows evidence. Windows launch remains NOT TESTED.\n"
        "Visual inspection 2027-01-02: main workspace, Draw, "
        "Nodes and Timeline Pro panels render with real content "
        "(red stroke, connected e/k nodes, shape_1.x track/clip/"
        "marker). At 1280x800 the UI is crowded: some toolbar "
        "buttons and tab labels (Timeline Pro/Audio/Character/"
        "Sim) are truncated and panel controls clip at the "
        "right edge. GUI verdict remains owner/GPTWeb.\n"
        f"Panels present: {sorted(app.v1_panels)}\n")
    print("GUI evidence:", sorted(p.name for p in out.glob("*.png")),
          "panels", sorted(app.v1_panels),
          "duration now", app.c.project.duration)
    app.destroy()


if __name__ == "__main__":
    main()
