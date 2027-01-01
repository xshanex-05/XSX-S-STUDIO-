"""Android companion project workflow contract.

Pins the phone workflow end to end: new 2D/3D/Hybrid project,
overview, preview, storyboard add/edit/delete, timeline
add/edit/delete, offline drafts, sync conflict, render,
download, and the limitations disclosure. Ops emitted by the UI
must be ops the sync server actually accepts (checked against
platform/sync/xsx_sync/server.py), with shot add/delete kept
phone-local and synced by manifest PUT.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ANDROID = REPO / "platform" / "android"
JAVA = ANDROID / "app/src/main/java/com/xshanex/xsxstudio"


def kt(rel):
    return (JAVA / rel).read_text(encoding="utf-8")


def all_kt():
    return "\n".join(p.read_text(encoding="utf-8")
                     for p in sorted(JAVA.rglob("*.kt")))


class TestNewProject(unittest.TestCase):
    def test_dimensions_2d_3d_hybrid(self):
        src = kt("ui/MainActivity.kt")
        for label, value in (("2D / Motion Graphics", "2d"),
                             ("3D Animation", "3d"),
                             ("Hybrid (2D + 3D)", "hybrid")):
            self.assertIn(label, src)
            self.assertIn(f'to "{value}"', src)
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        self.assertIn('dim not in ("2d","3d","hybrid")', server)

    def test_fps_duration_validated_and_created_project_opens(self):
        src = kt("ui/MainActivity.kt")
        self.assertIn("api.createProject(name, dim, fps, duration)", src)
        self.assertIn("fps > 240", src)
        self.assertIn("duration > 3600", src)
        self.assertIn("ProjectActivity::class.java", src)


class TestOverviewPreview(unittest.TestCase):
    def test_overview_sections_and_edits(self):
        src = kt("ui/ProjectActivity.kt")
        for needle in ('"Overview"', '"Scenes"', '"Characters"',
                       '"Assets"', '"Shots"', "Edit.projectRename",
                       "Edit.statusSet", "Edit.timelineSet"):
            self.assertIn(needle, src)

    def test_preview_player_controls_and_offline(self):
        src = kt("ui/PreviewActivity.kt")
        for needle in ("playCached", "frame_%05d-%s.%s",
                       "fps.txt", "Offline — cached frames"):
            self.assertIn(needle, src)
        layout = (ANDROID / "app/src/main/res/layout/activity_preview.xml"
                  ).read_text(encoding="utf-8")
        for view_id in ("frameImage", "scrub", "playButton",
                        "prevButton", "nextButton"):
            self.assertIn(view_id, layout)


class TestStoryboardTimelineEdits(unittest.TestCase):
    def test_storyboard_add_edit_delete_status(self):
        src = kt("ui/StoryboardActivity.kt")
        for needle in ("Add shot", "Edit.shotAdd", "Edit.shotDelete",
                       "Edit.shotUpdate", "Edit.statusSet",
                       "already exists", "end must be after start"):
            self.assertIn(needle, src)

    def test_shot_update_fields_are_server_patchable(self):
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        match = re.search(r"_SHOT_PATCH_FIELDS = \{([^}]*)\}", server)
        self.assertIsNotNone(match)
        patchable = set(re.findall(r'"([^"]+)"', match.group(1)))
        src = kt("ui/StoryboardActivity.kt")
        fields_block = src[src.index("val fields = JSONObject()"):]
        fields_block = fields_block[:fields_block.index("applyEdit")]
        emitted = set(re.findall(r'\.put\("([^"]+)"', fields_block))
        self.assertTrue(emitted)
        self.assertLessEqual(emitted, patchable)

    def test_timeline_add_edit_delete(self):
        src = kt("ui/TimelineActivity.kt")
        for needle in ("Add keyframe", "Edit.keyframeSet",
                       "Edit.keyframeDelete", "Delete keyframe",
                       "trackKeyCount", "at least one key"):
            self.assertIn(needle, src)

    def test_local_only_ops_never_sent_to_patch(self):
        models = kt("net/Models.kt")
        self.assertIn('LOCAL_ONLY_OPS = setOf("shot.add", "shot.delete")',
                      models)
        api = kt("net/HttpXsxApi.kt")
        self.assertIn("edits.none { it.isLocalOnly }", api)
        self.assertIn('remove("content_hash")', api)
        draft = kt("data/DraftEditor.kt")
        self.assertIn('"shot.add" -> applyShotAdd', draft)
        self.assertIn('"shot.delete" -> applyShotDelete', draft)

    def test_unknown_draft_ops_dropped(self):
        self.assertIn("if (op !in KNOWN_OPS) return null",
                      kt("net/Models.kt"))

    def test_every_emitted_patch_op_exists_on_server(self):
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        server_ops = set(re.findall(r'kind == "([^"]+)"', server))
        self.assertTrue(server_ops)
        models = kt("net/Models.kt")
        known = re.search(r"KNOWN_OPS = setOf\((.*?)\) \+ LOCAL_ONLY_OPS",
                          models, re.S)
        self.assertIsNotNone(known)
        client_ops = set(re.findall(r'"([^"]+)"', known.group(1)))
        self.assertLessEqual(client_ops, server_ops)


class TestDraftSyncConflictOffline(unittest.TestCase):
    def test_drafts_atomic_and_preserved(self):
        cache = kt("data/CacheStore.kt")
        self.assertIn("writeAtomic", cache)
        self.assertIn('dest.name + ".tmp"', cache)
        self.assertIn('it.name.endsWith(".json")', cache)

    def test_conflict_ui_three_choices(self):
        src = kt("ui/ProjectActivity.kt")
        for needle in ("Sync conflict", "Keep mine",
                       "Take workstation", "Decide later",
                       "Nothing has been overwritten",
                       "forceBaseRevision = conflict.serverRevision"):
            self.assertIn(needle, src)

    def test_offline_fallbacks(self):
        self.assertIn("showCached", kt("ui/ProjectActivity.kt"))
        self.assertIn("showOfflineEmpty", kt("ui/MainActivity.kt"))
        self.assertIn("getString(R.string.offline)",
                      kt("ui/MainActivity.kt"))
        # Expired pairing still reads cache/drafts.
        self.assertIn("Pairing expired or revoked",
                      kt("ui/ProjectActivity.kt"))

    def test_401_surfaces_as_repair(self):
        self.assertIn("err.status == 401", kt("ui/MainActivity.kt"))
        self.assertIn("err.status == 401", kt("ui/ProjectActivity.kt"))


class TestRenderDownload(unittest.TestCase):
    def test_render_range_monitor_cancel(self):
        project = kt("ui/ProjectActivity.kt")
        self.assertIn("api.startRender(projectId, kinds[which],", project)
        self.assertIn("start ≤ end", project)
        self.assertIn("unsynced draft", project)
        main = kt("ui/MainActivity.kt")
        self.assertIn("api.cancelRender(job.projectId, job.id)", main)
        self.assertIn("schedulePoll", main)
        # No invented progress percentage.
        self.assertNotIn("progress %", all_kt().replace(
            "no progress percentage", "").replace(
            "progress percentage, so none is invented", ""))

    def test_downloads_via_saf(self):
        self.assertIn("CreateDocument", kt("ui/MainActivity.kt"))
        self.assertIn("CreateDocument", kt("ui/ProjectActivity.kt"))
        self.assertIn("api.downloadAsset(projectId, path, tmp)",
                      kt("ui/ProjectActivity.kt"))
        self.assertIn("OpenMultipleDocuments",
                      kt("ui/ProjectActivity.kt"))


class TestLimitationsUi(unittest.TestCase):
    def test_limits_disclose_heavy_and_offline_and_transport(self):
        src = kt("ui/LimitsActivity.kt")
        for needle in ("ON THE WORKSTATION ONLY", "OFFLINE LIMITS",
                       "SYNC AND CONFLICTS", "CONNECTION AND TOKEN",
                       "HTTPS by default", "explicit warning opt-in",
                       "never sent unencrypted",
                       "Backup and device", "pairing again",
                       "no\n              progress percentage"):
            self.assertIn(needle, src)

    def test_limits_reachable_from_connect_and_more(self):
        self.assertIn("LimitsActivity::class.java",
                      kt("ui/ConnectActivity.kt"))
        self.assertIn("LimitsActivity::class.java",
                      kt("ui/MainActivity.kt"))


if __name__ == "__main__":
    unittest.main()
