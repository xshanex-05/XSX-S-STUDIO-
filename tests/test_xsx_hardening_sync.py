"""Hardening regressions for the XSX sync server/client + Android source.

Run: python3 -m unittest tests.test_xsx_hardening_sync -v
Each test pins one probed bug: symlink escapes (asset write, file /
preview listing), Authorization leaking across redirects, malformed
manifest sections poisoning list/health, keep-alive desync after an
early error, bad Content-Length, patch-op type crashes, render jobs
persisted before validation / unbounded frame ranges, and project
creation failing on long or dotted names.  Android fixes are source
checks only (no device here).
"""
import hashlib
import json
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'platform' / 'sync'))

from xsx_sync.client import SyncClient, SyncClientError  # noqa: E402
from xsx_sync.server import (SyncError, SyncStore, content_hash,  # noqa: E402
                             migrate_manifest, serve)


def rich_manifest(name="Demo"):
    manifest = migrate_manifest({"version": 0, "project": {"name": name}})
    project = manifest["project"]
    project["motions"] = [{"name": "wave", "duration": 1.0,
                           "tracks": {"arm": [{"time": 0.0, "value": 0.0,
                                               "interp": "smooth"}]}}]
    project["director"]["shots"] = [{
        "id": "s1", "start": 0.0, "end": 2.0, "subject": "hero"}]
    manifest["content_hash"] = content_hash(project)
    return manifest


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.server, self.code = serve(
            "127.0.0.1", 0, self.root, pairing_code="12345678")
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.client = SyncClient(self.base)
        self.client.pair(self.code, "phone-1", "test phone")
        self.client.create_project(name="Demo", id="demo")
        self.project_dir = self.root / "projects" / "demo"

    def status_of(self, fn):
        with self.assertRaises(SyncClientError) as ctx:
            fn()
        return ctx.exception.status


class SymlinkTests(ServerCase):
    def test_put_asset_through_symlinked_dir_rejected(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (self.project_dir / "link").symlink_to(outside,
                                               target_is_directory=True)
        data = b"pwned"
        status = self.status_of(lambda: self.client.upload_asset(
            "demo", "link/evil.txt", data))
        self.assertIn(status, (400, 403))
        self.assertFalse((outside / "evil.txt").exists())

    def test_put_asset_onto_symlink_to_outside_rejected(self):
        outside_file = Path(self.tmp.name) / "victim.txt"
        outside_file.write_text("original")
        (self.project_dir / "a.txt").symlink_to(outside_file)
        status = self.status_of(lambda: self.client.upload_asset(
            "demo", "a.txt", b"overwritten"))
        self.assertIn(status, (400, 403))
        self.assertEqual(outside_file.read_text(), "original")

    def test_list_and_preview_skip_escaping_symlinks(self):
        secret = Path(self.tmp.name) / "secret.png"
        secret.write_bytes(b"secret-bytes")
        exports = self.project_dir / "exports"
        exports.mkdir(exist_ok=True)
        (exports / "frame_0001.png").write_bytes(b"real")
        (exports / "leak.png").symlink_to(secret)
        names = [e["path"] for e in self.client.list_exports("demo")
                 ["exports"]]
        self.assertEqual(names, ["frame_0001.png"])
        frames = self.client.preview_frames("demo")["frames"]
        self.assertEqual([f["path"] for f in frames], ["frame_0001.png"])
        self.assertNotIn(hashlib.sha256(b"secret-bytes").hexdigest(),
                         [f["sha256"] for f in frames])


class ManifestTests(ServerCase):
    def test_malformed_sections_rejected_on_push(self):
        for section, bad in [("metadata", "x"), ("assets", {}),
                             ("assets", ["x"]), ("timeline", []),
                             ("director", "x"), ("motions", {}),
                             ("project_types", "3d"), ("fps", "fast"),
                             ("fps", float("nan"))]:
            manifest = rich_manifest()
            manifest["project"][section] = bad
            manifest.pop("content_hash", None)
            with self.assertRaises(SyncError) as ctx:
                migrate_manifest(manifest)
            self.assertEqual(ctx.exception.status, 422, section)
        # And through the API: 422, project untouched, list healthy.
        manifest = rich_manifest()
        manifest["project"]["metadata"] = "x"
        manifest.pop("content_hash", None)
        status = self.status_of(
            lambda: self.client.push("demo", 1, manifest))
        self.assertEqual(status, 422)
        self.assertEqual(len(self.client.list_projects()["projects"]), 1)
        self.assertTrue(self.client.health()["ok"])

    def test_malformed_on_disk_does_not_poison_list_or_health(self):
        broken = self.root / "projects" / "broken"
        broken.mkdir(parents=True)
        manifest = rich_manifest("Broken")
        manifest["project"]["metadata"] = "x"
        manifest.pop("content_hash", None)
        (broken / "project.xsx.json").write_text(json.dumps(manifest))
        (broken / "sync.json").write_text(json.dumps(
            {"revision": 1, "vector": {}}))
        ids = [p["id"] for p in self.client.list_projects()["projects"]]
        self.assertEqual(ids, ["demo"])
        self.assertTrue(self.client.health()["ok"])


class PatchTests(ServerCase):
    def setUp(self):
        super().setUp()
        self.client.push("demo", 1, rich_manifest())
        self.revision = 2

    def patch_status(self, ops):
        return self.status_of(
            lambda: self.client.patch("demo", self.revision, ops))

    def test_timeline_set_bad_values_400_not_500(self):
        for value in ("abc", float("nan"), float("inf"), True, 0, -24):
            self.assertEqual(
                self.patch_status([{"op": "timeline.set", "fps": value}]),
                400, repr(value))
        self.assertEqual(
            self.patch_status([{"op": "timeline.set"}]), 400)

    def test_shot_update_bad_types_400_not_500(self):
        for fields in ({"start": "abc"}, {"end": float("nan")},
                       {"lens_mm": "50"}, {"subject": 3},
                       {"start": 5.0, "end": 1.0}):
            self.assertIn(self.patch_status(
                [{"op": "shot.update", "shot_id": "s1",
                  "fields": fields}]), (400, 422), repr(fields))

    def test_keyframe_delete_bad_time_400_not_500(self):
        for when in ("abc", float("nan"), None, True):
            self.assertEqual(self.patch_status(
                [{"op": "keyframe.delete", "motion": "wave",
                  "channel": "arm", "time": when}]), 400, repr(when))

    def test_valid_patch_still_works(self):
        result = self.client.patch("demo", self.revision, [
            {"op": "timeline.set", "fps": 30},
            {"op": "shot.update", "shot_id": "s1",
             "fields": {"end": 3.0}}])
        self.assertEqual(result["revision"], self.revision + 1)


class RenderTests(ServerCase):
    def test_invalid_render_leaves_no_job(self):
        bad_bodies = [
            {"frame_start": 1, "frame_end": 10 ** 9},
            {"frame_start": 1, "frame_end": 200_000},
            {"frame_start": "1", "frame_end": 4},
            {"frame_start": 1.5, "frame_end": 4},
            {"frame_start": True, "frame_end": 4},
            {"scene": 42},
            {"blend_path": 42},
            {"blend_path": "../escape.blend"},
            {"blend_path": "notes.txt"},
            {"kind": "bogus"},
        ]
        for body in bad_bodies:
            status = self.status_of(
                lambda b=body: self.client.trigger_render("demo", **b))
            self.assertEqual(status, 400, repr(body))
            self.assertEqual(self.client.list_renders("demo")["renders"],
                             [], repr(body))

    def test_valid_render_still_queues(self):
        job = self.client.trigger_render("demo", frame_start=1,
                                         frame_end=24)
        self.assertEqual(job["status"], "queued")


class CreateIdTests(ServerCase):
    def test_long_and_dotted_names_get_safe_ids(self):
        long_name = "My Very Long Animation Project " + "x" * 80
        created = self.client.create_project(name=long_name)
        self.assertLessEqual(len(created["id"]), 64)
        self.assertNotIn("..", created["id"])
        dotted = self.client.create_project(name="...dots...everywhere...")
        self.assertNotIn("..", dotted["id"])
        self.assertTrue(dotted["id"][0].isalnum())
        unicode_only = self.client.create_project(name="မြန်မာ")
        self.assertTrue(unicode_only["id"].startswith("project-"))

    def test_explicit_bad_id_still_400(self):
        self.assertEqual(self.status_of(lambda: self.client.create_project(
            name="Fine", id="../escape")), 400)


class KeepAliveTests(ServerCase):
    def _read_response(self, sock_file):
        status = sock_file.readline().decode().strip()
        headers = {}
        while True:
            line = sock_file.readline().decode().strip()
            if not line:
                break
            key, _, value = line.partition(":")
            headers[key.lower()] = value.strip()
        body = sock_file.read(int(headers.get("content-length", 0)))
        return status, headers, body

    def test_early_401_body_not_parsed_as_next_request(self):
        body = json.dumps({"name": "Nope"}).encode()
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=10) as sock:
            fh = sock.makefile("rb")
            sock.sendall(
                b"POST /v1/projects HTTP/1.1\r\nHost: x\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: " + str(len(body)).encode() +
                b"\r\n\r\n" + body)
            status, _, _ = self._read_response(fh)
            self.assertIn("401", status)
            # Same connection: must be answered as health, not as a
            # parse of the leftover JSON body.
            sock.sendall(
                b"GET /v1/health HTTP/1.1\r\nHost: x\r\n"
                b"Authorization: Bearer " +
                self.client.token.encode() + b"\r\n\r\n")
            status, _, payload = self._read_response(fh)
            self.assertIn("200", status)
            self.assertTrue(json.loads(payload)["ok"])

    def test_bad_content_length_400_not_500(self):
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=10) as sock:
            fh = sock.makefile("rb")
            sock.sendall(
                b"POST /v1/projects HTTP/1.1\r\nHost: x\r\n"
                b"Content-Length: abc\r\n\r\n{}")
            status, headers, _ = self._read_response(fh)
            self.assertIn("400", status)
            self.assertEqual(headers.get("connection"), "close")


class RedirectTests(unittest.TestCase):
    def test_authorization_not_forwarded_across_redirect(self):
        seen = []

        class Target(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
        threading.Thread(target=target.serve_forever,
                         daemon=True).start()
        self.addCleanup(target.shutdown)
        self.addCleanup(target.server_close)
        target_url = (f"http://127.0.0.1:{target.server_address[1]}"
                      "/v1/health")

        class Redirector(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", target_url)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        redirector = ThreadingHTTPServer(("127.0.0.1", 0), Redirector)
        threading.Thread(target=redirector.serve_forever,
                         daemon=True).start()
        self.addCleanup(redirector.shutdown)
        self.addCleanup(redirector.server_close)
        client = SyncClient(
            f"http://127.0.0.1:{redirector.server_address[1]}",
            token="<redacted>")
        with self.assertRaises(SyncClientError) as ctx:
            client.health()
        self.assertEqual(ctx.exception.status, 302)
        self.assertEqual(seen, [])  # target never even contacted


class AndroidSourceTests(unittest.TestCase):
    """Source-only guards (no Android device in this environment)."""

    def read(self, rel):
        return (ROOT / "platform" / "android" / "app" / "src" / "main"
                / "java" / "com" / "xshanex" / "xsxstudio" / rel
                ).read_text()

    def test_server_url_link_local_requires_ipv6_literal(self):
        src = self.read("net/ServerUrl.kt")
        self.assertIn("h.contains(':')", src)
        # The fe8.. check must be guarded by the colon test.
        self.assertLess(src.index("h.contains(':')"),
                        src.index('h.startsWith("fe8")'))

    def test_preview_downsamples_and_rejects_non_finite_fps(self):
        src = self.read("ui/PreviewActivity.kt")
        self.assertIn("inJustDecodeBounds", src)
        self.assertIn("inSampleSize", src)
        self.assertIn("isFinite()", src)


class StoreUnitTests(unittest.TestCase):
    def test_derive_id_bounds(self):
        for name in ("a" * 200, "..x..y..", "!!!", "Normal Name"):
            derived = SyncStore._derive_id(name)
            self.assertLessEqual(len(derived), 64, name)
            self.assertNotIn("..", derived, name)
            SyncStore._check_id(derived, "id")  # must not raise


if __name__ == "__main__":
    unittest.main()
