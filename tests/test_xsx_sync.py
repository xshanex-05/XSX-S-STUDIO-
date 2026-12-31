"""XSX sync server + Windows package tests.

Run: python3 -m unittest tests.test_xsx_sync -v
Covers: 401 on every endpoint without a token, pairing (single-use,
hashed storage, lockout), project create/list/open, sync push/pull,
409 conflict with both revisions preserved, lightweight patch
(keyframe/shot/status), asset sha256 upload/download, render
trigger/monitor/cancel with a callback executor, export
list/download, manifest migration, interrupted-write recovery,
TLS/localhost bind rules, and the reproducible Windows package
(structure + checksums; Windows launch itself is NOT TESTED here).
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'platform' / 'sync'))
sys.path.insert(0, str(ROOT / 'platform' / 'windows'))

from xsx_sync.client import SyncClient, SyncClientError  # noqa: E402
from xsx_sync.server import (SyncStore, blender_render_command,  # noqa: E402
                                  migrate_manifest, serve)
from build_windows_package import build, verify  # noqa: E402


def rich_manifest(name="Demo"):
    manifest = migrate_manifest({"version": 0, "project": {"name": name}})
    project = manifest["project"]
    project["motions"] = [{"name": "wave", "duration": 1.0,
                           "tracks": {"arm": [{"time": 0.0, "value": 0.0,
                                               "interp": "smooth"}]},
                           "markers": [], "events": [],
                           "quat_channels": []}]
    project["director"]["shots"] = [{
        "id": "s1", "start": 0.0, "end": 2.0, "subject": "hero",
        "purpose": "intro", "scale": "medium", "camera_id": None,
        "scene_id": None, "lens_mm": 50.0}]
    from xsx_sync.server import content_hash
    manifest["content_hash"] = content_hash(project)
    return manifest


class ServerCase(unittest.TestCase):
    executor = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.server, self.code = serve(
            "127.0.0.1", 0, self.root, pairing_code="12345678",
            render_executor=self.executor)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{port}"
        self.anon = SyncClient(self.base)
        self.client = SyncClient(self.base)
        self.client.pair(self.code, "phone-1", "test phone")

    def raw(self, method, path, token=None, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        hdrs = dict(headers or {})
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()


class AuthTests(ServerCase):
    def test_everything_401_without_token(self):
        for method, path in [
                ("GET", "/v1/health"), ("GET", "/v1/projects"),
                ("POST", "/v1/projects"), ("GET", "/v1/projects/demo"),
                ("GET", "/v1/projects/demo/sync"),
                ("PUT", "/v1/projects/demo/sync"),
                ("POST", "/v1/projects/demo/patch"),
                ("GET", "/v1/projects/demo/assets"),
                ("PUT", "/v1/projects/demo/assets/a.png"),
                ("GET", "/v1/projects/demo/assets/a.png"),
                ("GET", "/v1/projects/demo/renders"),
                ("POST", "/v1/projects/demo/renders"),
                ("POST", "/v1/projects/demo/renders/x/cancel"),
                ("GET", "/v1/projects/demo/exports"),
                ("GET", "/v1/projects/demo/exports/out.mp4"),
                ("GET", "/v1/projects/demo/preview/frames"),
                ("GET", "/v1/projects/demo/preview/file/exports/f.png"),
                ("POST", "/v1/auth/revoke")]:
            status, _ = self.raw(method, path, body={})
            self.assertEqual(status, 401, f"{method} {path}")
            status, _ = self.raw(method, path, token="wrong-token",
                                 body={})
            self.assertEqual(status, 401, f"{method} {path} bad token")

    def test_health_authenticated_and_labelled_dev_mode(self):
        health = self.client.health()
        self.assertTrue(health["ok"])
        self.assertEqual(health["mode"], "localhost-dev-http")

    def test_pairing_single_use_and_hashed_storage(self):
        with self.assertRaises(SyncClientError) as ctx:
            SyncClient(self.base).pair(self.code, "phone-2")
        self.assertEqual(ctx.exception.status, 401)
        stored = (self.root / "auth.json").read_text()
        self.assertNotIn(self.client.token, stored)
        self.assertNotIn(self.code, stored)
        self.assertIn(hashlib.sha256(
            self.client.token.encode()).hexdigest(), stored)

    def test_wrong_pairing_code_and_revoke(self):
        self.server.store.set_pairing_code("87654321")
        with self.assertRaises(SyncClientError):
            SyncClient(self.base).pair("00000000", "phone-3")
        self.client._json("POST", "/v1/auth/revoke", {})
        with self.assertRaises(SyncClientError) as ctx:
            self.client.health()
        self.assertEqual(ctx.exception.status, 401)


class ProjectSyncTests(ServerCase):
    def setUp(self):
        super().setUp()
        self.created = self.client.create_project(
            id="demo", manifest=rich_manifest())
        self.assertEqual(self.created["revision"], 1)

    def test_list_open_pull(self):
        listing = self.client.list_projects()["projects"]
        self.assertEqual([p["id"] for p in listing], ["demo"])
        opened = self.client.open_project("demo")
        self.assertEqual(opened["manifest"]["project"]["name"], "Demo")
        self.assertTrue(self.client.pull("demo", since=1)["up_to_date"])
        self.assertFalse(self.client.pull("demo", since=0)["up_to_date"])
        with self.assertRaises(SyncClientError) as ctx:
            self.client.create_project(id="demo", name="Again")
        self.assertEqual(ctx.exception.status, 409)

    def test_push_and_conflict_preserves_both(self):
        manifest = rich_manifest()
        manifest["project"]["idea"] = "phone edit"
        from xsx_sync.server import content_hash
        manifest["content_hash"] = content_hash(manifest["project"])
        pushed = self.client.push("demo", 1, manifest)
        self.assertEqual(pushed["revision"], 2)
        self.assertEqual(pushed["vector"]["phone-1"], 2)
        # Stale base -> 409, server untouched, client copy preserved.
        stale = rich_manifest()
        stale["project"]["idea"] = "stale edit"
        stale["content_hash"] = content_hash(stale["project"])
        status, raw = self.raw(
            "PUT", "/v1/projects/demo/sync", token=self.client.token,
            body={"base_revision": 1, "manifest": stale})
        self.assertEqual(status, 409)
        payload = json.loads(raw)
        self.assertEqual(payload["server_revision"], 2)
        self.assertEqual(payload["server_manifest"]["project"]["idea"],
                         "phone edit")
        self.assertEqual(payload["client_manifest"]["project"]["idea"],
                         "stale edit")
        conflict = self.root / "projects/demo/conflicts" / (
            payload["conflict_id"] + ".json")
        self.assertTrue(conflict.is_file())
        self.assertEqual(self.client.open_project("demo")
                         ["manifest"]["project"]["idea"], "phone edit")

    def test_patch_keyframe_shot_status_preserved(self):
        patched = self.client.patch("demo", 1, [
            {"op": "keyframe.set", "motion": "wave", "channel": "arm",
             "time": 0.5, "value": 1.25},
            {"op": "shot.update", "shot_id": "s1",
             "fields": {"end": 3.0, "lens_mm": 35.0}},
            {"op": "status.set", "shot_id": "s1", "status": "review"},
            {"op": "status.set", "status": "in_progress"}])
        self.assertEqual(patched["revision"], 2)
        project = self.client.open_project("demo")["manifest"]["project"]
        keys = project["motions"][0]["tracks"]["arm"]
        self.assertEqual([k["time"] for k in keys], [0.0, 0.5])
        self.assertEqual(keys[1]["value"], 1.25)
        shot = project["director"]["shots"][0]
        self.assertEqual((shot["end"], shot["lens_mm"]), (3.0, 35.0))
        self.assertEqual(project["metadata"]["shot_status"]["s1"],
                         "review")
        self.assertEqual(project["metadata"]["status"], "in_progress")
        with self.assertRaises(SyncClientError) as ctx:
            self.client.patch("demo", 1, [{"op": "status.set",
                                           "status": "final"}])
        self.assertEqual(ctx.exception.status, 409)  # stale base

    def test_asset_sha_roundtrip_and_mismatch(self):
        data = b"fake-png-bytes"
        result = self.client.upload_asset(
            "demo", "assets/hero.png", data, asset_id="hero",
            kind="image")
        self.assertEqual(result["sha256"],
                         hashlib.sha256(data).hexdigest())
        self.assertEqual(self.client.download_asset(
            "demo", "assets/hero.png"), data)
        assets = self.client._json("GET", "/v1/projects/demo/assets")
        self.assertEqual(assets["assets"][0]["sha256"], result["sha256"])
        req = urllib.request.Request(
            self.base + "/v1/projects/demo/assets/assets/bad.png",
            data=data, method="PUT",
            headers={"Authorization": f"Bearer {self.client.token}",
                     "X-Sha256": "0" * 64})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 422)
        self.assertFalse((self.root / "projects/demo/assets/bad.png")
                         .exists())
        status, _ = self.raw("GET", "/v1/projects/demo/assets/"
                             "../sync.json", token=self.client.token)
        self.assertIn(status, (400, 404))

    def test_export_listing_and_download(self):
        exports = self.root / "projects/demo/exports"
        exports.mkdir(parents=True, exist_ok=True)
        (exports / "final.mp4").write_bytes(b"mp4-bytes")
        listing = self.client.list_exports("demo")["exports"]
        self.assertEqual([e["path"] for e in listing], ["final.mp4"])
        self.assertEqual(listing[0]["sha256"], hashlib.sha256(
            b"mp4-bytes").hexdigest())
        self.assertEqual(self.client.download_export("demo", "final.mp4"),
                         b"mp4-bytes")

    def test_preview_frames_listing_and_download(self):
        project = self.root / "projects/demo"
        (project / "exports").mkdir(parents=True, exist_ok=True)
        (project / "exports/frame_0010.png").write_bytes(b"png-10")
        (project / "exports/frame_0002.PNG").write_bytes(b"png-2")
        (project / "exports/notes.txt").write_bytes(b"not a frame")
        (project / "renders/job1").mkdir(parents=True, exist_ok=True)
        (project / "renders/job1/frame_0001.png").write_bytes(b"png-r1")
        result = self.client.preview_frames("demo")
        self.assertEqual(result["project_id"], "demo")
        self.assertEqual(result["fps"], 24.0)
        frames = result["frames"]
        # PNG only, exports before renders, natural (numeric) order.
        self.assertEqual([(f["source"], f["path"]) for f in frames], [
            ("exports", "frame_0002.PNG"),
            ("exports", "frame_0010.png"),
            ("renders", "job1/frame_0001.png")])
        self.assertEqual(frames[0]["sha256"], hashlib.sha256(
            b"png-2").hexdigest())
        self.assertEqual(frames[0]["size"], 5)
        for frame, expected in zip(frames,
                                   [b"png-2", b"png-10", b"png-r1"]):
            self.assertTrue(frame["download_path"].startswith(
                "/v1/projects/demo/preview/file/"))
            self.assertEqual(self.client.download_preview_frame(
                frame["download_path"]), expected)
        # Non-PNG, traversal and unknown source are not served.
        for path in ("/v1/projects/demo/preview/file/exports/notes.txt",
                     "/v1/projects/demo/preview/file/exports/../sync.json",
                     "/v1/projects/demo/preview/file/conflicts/x.png",
                     "/v1/projects/nope/preview/frames"):
            status, _ = self.raw("GET", path, token=self.client.token)
            self.assertIn(status, (400, 404), path)

    def test_render_queued_without_executor_then_cancel(self):
        job = self.client.trigger_render("demo", kind="preview",
                                         frame_start=1, frame_end=24)
        self.assertEqual(job["status"], "queued")  # never faked done
        cancelled = self.client.cancel_render("demo", job["id"])
        self.assertEqual(cancelled["status"], "cancelled")
        with self.assertRaises(SyncClientError) as ctx:
            self.client.cancel_render("demo", job["id"])
        self.assertEqual(ctx.exception.status, 409)


class RenderExecutorTests(ServerCase):
    @staticmethod
    def executor(job, project_dir, cancel):
        if job["frame_end"] > 100:
            cancel.wait(timeout=10)
            return {"note": "stopped"}
        return {"frames": job["frame_end"] - job["frame_start"] + 1}

    def wait_status(self, job_id, wanted, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.client.get_render("demo", job_id)
            if job["status"] in wanted:
                return job
            time.sleep(0.05)
        self.fail(f"job never reached {wanted}: {job}")

    def test_render_trigger_monitor_cancel(self):
        self.client.create_project(id="demo", name="Demo")
        job = self.client.trigger_render("demo", kind="final",
                                         frame_start=1, frame_end=12)
        done = self.wait_status(job["id"], {"done"})
        self.assertEqual(done["detail"]["frames"], 12)
        long_job = self.client.trigger_render("demo", frame_start=1,
                                              frame_end=500)
        self.wait_status(long_job["id"], {"running"})
        self.client.cancel_render("demo", long_job["id"])
        self.wait_status(long_job["id"], {"cancelled"})


class ManifestAndRecoveryTests(unittest.TestCase):
    def test_migration_v0_and_reject_future_and_bad_hash(self):
        migrated = migrate_manifest({"project": {"name": "Old"}})
        self.assertEqual(migrated["version"], 1)
        self.assertIn("timeline", migrated["project"])
        with self.assertRaises(Exception):
            migrate_manifest({"format": "xsx-project", "version": 99,
                              "project": {"name": "Future"}})
        bad = rich_manifest()
        bad["content_hash"] = "0" * 64
        with self.assertRaises(Exception):
            migrate_manifest(bad)

    def test_interrupted_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SyncStore(Path(tmp))
            store.create_project({"id": "demo", "name": "Demo"}, "c1")
            project_dir = Path(tmp) / "projects/demo"
            (project_dir / "project.xsx.json.tmp-deadbeef").write_text(
                "partial")
            jobs = [{"id": "j1", "status": "running"}]
            (project_dir / "renders").mkdir(exist_ok=True)
            (project_dir / "renders/jobs.json").write_text(
                json.dumps(jobs))
            SyncStore(Path(tmp))  # restart triggers recovery
            self.assertFalse(
                (project_dir / "project.xsx.json.tmp-deadbeef").exists())
            recovered = json.loads(
                (project_dir / "renders/jobs.json").read_text())
            self.assertEqual(recovered[0]["status"], "interrupted")
            self.assertEqual(store.open_project("demo")["revision"], 1)
            self.assertTrue((project_dir / "journal.log").is_file())

    def test_manifest_opens_in_xsx_core(self):
        # Shared model proof: a manifest the sync server accepts must
        # open through the canonical xsx core (hash included).
        sys.path.insert(0, str(ROOT))
        from xsx import Project
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.xsx.json"
            path.write_text(json.dumps(rich_manifest()))
            project = Project.open(path)
            self.assertEqual(project.name, "Demo")
            self.assertEqual(project.director.shots[0].id, "s1")

    def test_blender_command_hook(self):
        argv = blender_render_command("blender", "scene.blend", {})
        self.assertEqual(argv[:3], ["blender", "-b", "scene.blend"])
        self.assertIn("bpy.ops.xsx.run_render_queue()", argv[-1])

    def test_lan_without_tls_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                serve("0.0.0.0", 0, Path(tmp) / "d")
            with self.assertRaises(SystemExit):
                serve("127.0.0.1", 0, Path(tmp) / "d",
                      tls_cert="only-cert.pem")

    @unittest.skipUnless(shutil.which("openssl"), "openssl needed")
    def test_https_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = Path(tmp) / "cert.pem", Path(tmp) / "key.pem"
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048",
                 "-keyout", str(key), "-out", str(cert), "-days", "1",
                 "-nodes", "-subj", "/CN=127.0.0.1"], check=True,
                capture_output=True)
            server, code = serve("127.0.0.1", 0, Path(tmp) / "d",
                                 pairing_code="12345678",
                                 tls_cert=str(cert), tls_key=str(key))
            thread = threading.Thread(target=server.serve_forever,
                                      daemon=True)
            thread.start()
            self.addCleanup(server.shutdown)
            import ssl
            context = ssl._create_unverified_context()
            port = server.server_address[1]
            req = urllib.request.Request(
                f"https://127.0.0.1:{port}/v1/health")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=10, context=context)
            self.assertEqual(ctx.exception.code, 401)  # TLS up, auth on
            self.assertEqual(server.mode, "https")


class WindowsPackageTests(unittest.TestCase):
    def test_reproducible_package_structure_and_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = build(Path(tmp) / "a")
            second = build(Path(tmp) / "b")
            self.assertEqual(first.read_bytes(), second.read_bytes(),
                             "same inputs must give identical zip")
            result = verify(first)
            self.assertEqual(result["version"], "0.1.0")
            self.assertGreater(result["files"], 30)
            sidecar = first.with_suffix(".zip.sha256").read_text()
            self.assertIn(hashlib.sha256(
                first.read_bytes()).hexdigest(), sidecar)
            import zipfile
            with zipfile.ZipFile(first) as archive:
                names = archive.namelist()
                install = archive.read(
                    "XSX-Studio-0.1.0/install.ps1").decode()
                nsi = archive.read(
                    "XSX-Studio-0.1.0/xsx-studio.nsi").decode()
            self.assertIn("scripts\\addons", install)
            self.assertIn("makensis", nsi)
            self.assertTrue(any(n.endswith("platform/sync/xsx_sync/server.py")
                                for n in names))


if __name__ == "__main__":
    unittest.main()
