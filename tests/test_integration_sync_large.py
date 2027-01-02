"""Large-project sync integration: externalized binary assets.

Run: python3 -m unittest tests.test_integration_sync_large -v
Pins: cel-editor layers + large base64 blobs externalize out of the
manifest into content-addressed files (manifest << the server's
16 MiB JSON cap even when the embedded form is > 16 MiB), upload /
download stream through the existing asset endpoint skipping
already-present hash-verified files, rehydration is exact and
hash-verified, a manifest referencing missing/corrupt assets is
rejected 422 with nothing stored, stale-base pushes still 409 with
both revisions preserved, and an interrupted (truncated) upload
never corrupts the previous file and retries cleanly.
"""
import base64
import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'platform' / 'sync'))

from xsx.project_assets import (  # noqa: E402
    CorruptAssetError, InvalidRefError, MissingAssetError,
    ProjectAssetError, collect_refs, content_hash,
    externalize_manifest, manifest_bytes, read_asset,
    rehydrate_manifest, verify_refs)
from xsx_sync.client import (  # noqa: E402
    SyncClient, SyncClientError, external_asset_refs)
from xsx_sync.server import MAX_JSON_BYTES, migrate_manifest, serve  # noqa: E402


def cel_asset(asset_id, layers):
    return {"id": asset_id, "kind": "cel", "path": f"{asset_id}.png",
            "sha256": None,
            "metadata": {"cel_editor": {
                "version": 1, "width": 64, "height": 64,
                "background": None,
                "layers": [{"id": f"L{i}", "name": f"Layer {i}",
                            "visible": True, "opacity": 1.0,
                            "locked": False, "strokes": [],
                            "image": base64.b64encode(blob).decode()}
                           for i, blob in enumerate(layers)]}}}


def manifest_with(assets, name="Big Demo", **metadata):
    manifest = migrate_manifest({"version": 0,
                                 "project": {"name": name}})
    manifest["project"]["assets"] = assets
    manifest["project"]["metadata"].update(metadata)
    manifest["content_hash"] = content_hash(manifest["project"])
    return manifest


class ProjectAssetsUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "proj"

    def test_cel_and_b64_always_generic_only_over_threshold(self):
        small = base64.b64encode(b"tiny").decode()
        big_blob = os.urandom(70_000)
        manifest = manifest_with(
            [cel_asset("a1", [b"tiny-layer"])],
            note="plain text, not base64!!",
            small_blob=small,
            embedded_b64=small,
            big=base64.b64encode(big_blob).decode(),
            long_text="hello world! " * 20_000)
        result = externalize_manifest(manifest, self.root)
        project = result.manifest["project"]
        layer = project["assets"][0]["metadata"]["cel_editor"][
            "layers"][0]["image"]
        self.assertEqual(layer["kind"], "cel_layer_image")
        self.assertEqual(layer["size"], len(b"tiny-layer"))
        self.assertEqual(project["metadata"]["small_blob"], small)
        self.assertEqual(
            project["metadata"]["embedded_b64"]["kind"],
            "embedded_b64")
        self.assertEqual(project["metadata"]["big"]["kind"],
                         "base64_blob")
        self.assertEqual(project["metadata"]["long_text"],
                         "hello world! " * 20_000)
        self.assertEqual(rehydrate_manifest(result.manifest, self.root),
                         manifest)
        self.assertLess(result.report["manifest_bytes_after"],
                        result.report["manifest_bytes_before"])
        # Input not mutated, no temp leftovers, files hash-verify.
        self.assertIsInstance(
            manifest["project"]["assets"][0]["metadata"]
            ["cel_editor"]["layers"][0]["image"], str)
        self.assertEqual(list(self.root.rglob("*.tmp-*")), [])
        self.assertTrue(verify_refs(result.manifest, self.root)
                        ["verified"])

    def test_dedupe_data_uri_bytes_and_idempotent(self):
        blob = os.urandom(80_000)
        manifest = manifest_with(
            [cel_asset("a1", [blob]), cel_asset("a2", [blob])],
            uri="data:image/png;base64,"
                + base64.b64encode(blob).decode())
        result = externalize_manifest(manifest, self.root)
        files = sorted((self.root / "assets").glob("*.bin"))
        self.assertEqual(len(files), 1)  # same blob three times, once
        self.assertEqual(len(result.refs), 1)
        self.assertEqual(result.report["externalized_occurrences"], 3)
        self.assertEqual(rehydrate_manifest(result.manifest, self.root),
                         manifest)
        again = externalize_manifest(result.manifest, self.root)
        self.assertEqual(again.manifest, result.manifest)
        self.assertEqual(again.report["externalized_occurrences"], 0)
        # Raw bytes values in a bare dict externalize/rehydrate too.
        bare = {"raw": os.urandom(80_000), "small": b"keep"}
        bare_result = externalize_manifest(bare, self.root)
        self.assertEqual(bare_result.manifest["small"], b"keep")
        self.assertEqual(
            rehydrate_manifest(bare_result.manifest, self.root), bare)

    def test_missing_corrupt_and_bad_refs_are_clear_errors(self):
        manifest = manifest_with([cel_asset("a1", [b"layer-bytes"])])
        result = externalize_manifest(manifest, self.root)
        ref = result.refs[0]
        target = self.root / ref["asset_ref"]
        target.write_bytes(b"corrupted!")
        with self.assertRaises(CorruptAssetError):
            rehydrate_manifest(result.manifest, self.root)
        with self.assertRaises(CorruptAssetError):
            verify_refs(result.manifest, self.root)
        # Re-externalizing the original repairs the corrupt file.
        externalize_manifest(manifest, self.root)
        self.assertEqual(read_asset(self.root, ref), b"layer-bytes")
        target.unlink()
        with self.assertRaises(MissingAssetError) as ctx:
            rehydrate_manifest(result.manifest, self.root)
        self.assertIn(ref["asset_ref"], str(ctx.exception))
        with self.assertRaises(MissingAssetError):
            externalize_manifest(result.manifest, self.root)
        bad = {"project": {"x": {"asset_ref": "../escape.bin",
                                  "sha256": "0" * 64, "size": 1,
                                  "kind": "base64_blob",
                                  "encoding": "base64"}}}
        with self.assertRaises(InvalidRefError):
            collect_refs(bad)
        with self.assertRaises(InvalidRefError):
            rehydrate_manifest(bad, self.root)

    def test_corrupt_cel_layer_refused_not_silently_kept(self):
        asset = cel_asset("a1", [b"ok"])
        asset["metadata"]["cel_editor"]["layers"][0]["image"] = \
            "not!!base64"
        with self.assertRaises(ProjectAssetError):
            externalize_manifest(manifest_with([asset]), self.root)


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "data"
        self.server, self.code = serve(
            "127.0.0.1", 0, self.root, pairing_code="12345678")
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.client = SyncClient(self.base)
        self.client.pair(self.code, "phone-1", "test phone")
        self.local = Path(self.tmp.name) / "local"
        self.project_dir = self.root / "projects" / "big"

    def assert_no_temp_leftovers(self):
        self.assertEqual(
            [p for p in Path(self.tmp.name).rglob("*.tmp-*")
             if p.is_file()], [])

    def raw_partial_upload(self, path, declared, body):
        """PUT declaring ``declared`` bytes, send only ``body``,
        then close the write side: a truncated/interrupted upload."""
        sha = hashlib.sha256(b"z" * declared).hexdigest()
        request = (
            f"PUT /v1/projects/big/assets/{path} HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            f"Content-Length: {declared}\r\n"
            f"X-Sha256: {sha}\r\n"
            f"Authorization: Bearer {self.client.token}\r\n\r\n"
        ).encode() + body
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=5) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
        return int(data.split(b" ", 2)[1])


class LargeSyncE2ETests(ServerCase):
    def test_over_16mib_project_round_trip(self):
        # 17 MiB of incompressible layer data across 4 layers:
        # embedded base64 alone is ~22.7 MB, over the JSON cap.
        layers = [os.urandom(17 * 1024 * 1024 // 4 + 12345)
                  for _ in range(4)]
        manifest = manifest_with([cel_asset("a1", layers)])
        self.assertGreater(manifest_bytes(manifest), MAX_JSON_BYTES)

        result = externalize_manifest(manifest, self.local)
        self.assertLess(manifest_bytes(result.manifest),
                        MAX_JSON_BYTES // 16)
        self.assertEqual(len(result.refs), 4)
        self.assertGreater(
            result.report["external_asset_bytes"], 16 * 1024 * 1024)
        self.assertEqual(external_asset_refs(result.manifest),
                         result.refs)

        created = self.client.create_with_external_assets(
            "big", result.manifest, self.local)
        self.assertEqual(sorted(created["assets"]["uploaded"]),
                         sorted(r["asset_ref"] for r in result.refs))
        self.assertEqual(created["assets"]["skipped"], [])
        for ref in result.refs:
            on_server = self.project_dir / ref["asset_ref"]
            self.assertEqual(on_server.stat().st_size, ref["size"])
            self.assertEqual(
                hashlib.sha256(on_server.read_bytes()).hexdigest(),
                ref["sha256"])
            status = self.client.asset_file_status(
                "big", ref["asset_ref"])
            self.assertEqual(status["sha256"], ref["sha256"])
            self.assertEqual(status["size"], ref["size"])
        self.assertIsNone(self.client.asset_file_status(
            "big", "assets/" + "0" * 64 + ".bin"))
        listing = self.client.list_asset_files("big")["files"]
        self.assertEqual(len(listing), 4)

        # Re-push at the new revision: everything skipped, no bytes
        # re-uploaded (safely retryable).
        again = self.client.push_with_external_assets(
            "big", created["revision"], result.manifest, self.local)
        self.assertEqual(again["assets"]["uploaded"], [])
        self.assertEqual(len(again["assets"]["skipped"]), 4)
        self.assertEqual(again["assets"]["bytes_uploaded"], 0)

        # Fresh client directory: pull + download + rehydrate exact.
        fresh = Path(self.tmp.name) / "fresh"
        pulled = self.client.pull_with_external_assets("big", fresh)
        self.assertEqual(len(pulled["asset_download"]["downloaded"]), 4)
        self.assertEqual(
            rehydrate_manifest(pulled["manifest"], fresh), manifest)
        pulled_again = self.client.pull_with_external_assets(
            "big", fresh)
        self.assertEqual(
            pulled_again["asset_download"]["downloaded"], [])
        self.assertEqual(
            len(pulled_again["asset_download"]["skipped"]), 4)
        self.assert_no_temp_leftovers()

    def test_missing_asset_push_422_then_upload_retry_and_conflict(self):
        manifest = manifest_with(
            [cel_asset("a1", [os.urandom(90_000)])])
        result = externalize_manifest(manifest, self.local)
        self.client.create_project(name="Big Demo", id="big")

        # Manifest first, assets not uploaded: 422, nothing stored.
        with self.assertRaises(SyncClientError) as ctx:
            self.client.push("big", 1, result.manifest)
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.payload["missing_assets"],
                         [result.refs[0]["asset_ref"]])
        opened = self.client.open_project("big")
        self.assertEqual(opened["revision"], 1)
        self.assertEqual(opened["manifest"]["project"]["assets"], [])

        # Proper order works; then a stale-base push conflicts 409
        # with both revisions preserved and the server untouched.
        pushed = self.client.push_with_external_assets(
            "big", 1, result.manifest, self.local)
        self.assertEqual(pushed["revision"], 2)
        with self.assertRaises(SyncClientError) as ctx:
            self.client.push_with_external_assets(
                "big", 1, result.manifest, self.local)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.payload["server_revision"], 2)
        self.assertEqual(self.client.open_project("big")["revision"], 2)
        conflicts = list((self.project_dir / "conflicts").glob("*.json"))
        self.assertEqual(len(conflicts), 1)
        journal = (self.project_dir / "journal.log").read_text()
        self.assertIn("external_assets.verified", journal)
        self.assertIn("asset.put", journal)
        self.assertNotIn(self.client.token, journal)

        # Create-with-refs straight to the server is refused too
        # (dangling manifest), with the retry path in the message.
        with self.assertRaises(SyncClientError) as ctx:
            self.client.create_project(
                id="other", manifest=result.manifest)
        self.assertEqual(ctx.exception.status, 422)

    def test_interrupted_upload_recovers_and_never_corrupts(self):
        blob = os.urandom(300_000)
        manifest = manifest_with([cel_asset("a1", [blob])])
        result = externalize_manifest(manifest, self.local)
        ref = result.refs[0]
        self.client.create_project(name="Big Demo", id="big")

        # Interrupted first upload: truncated body, nothing stored.
        status = self.raw_partial_upload(
            ref["asset_ref"], len(blob), blob[:50_000])
        self.assertEqual(status, 400)
        self.assertFalse((self.project_dir / ref["asset_ref"]).exists())
        self.assert_no_temp_leftovers()

        # Retry through the resumable helper lands it intact.
        report = self.client.upload_external_assets(
            "big", result.manifest, self.local)
        self.assertEqual(report["uploaded"], [ref["asset_ref"]])
        self.assertEqual(
            (self.project_dir / ref["asset_ref"]).read_bytes(), blob)

        # Interrupted overwrite attempt leaves the good file intact.
        status = self.raw_partial_upload(
            ref["asset_ref"], len(blob), b"x" * 10_000)
        self.assertEqual(status, 400)
        self.assertEqual(
            (self.project_dir / ref["asset_ref"]).read_bytes(), blob)
        self.assert_no_temp_leftovers()
        self.assertTrue(self.client.health()["ok"])

        # Corrupt local copy is replaced by download; a missing
        # server asset fails clearly, keeps other downloads, and a
        # retry after uploading it skips what already landed.
        other_blob = os.urandom(90_000)
        manifest2 = manifest_with(
            [cel_asset("a1", [blob]), cel_asset("a2", [other_blob])])
        result2 = externalize_manifest(manifest2, self.local)
        fresh = Path(self.tmp.name) / "fresh"
        (fresh / ref["asset_ref"]).parent.mkdir(parents=True)
        (fresh / ref["asset_ref"]).write_bytes(b"corrupt local")
        with self.assertRaises(SyncClientError) as ctx:
            self.client.download_external_assets(
                "big", result2.manifest, fresh)
        self.assertEqual(ctx.exception.status, 404)
        report = ctx.exception.payload["report"]
        self.assertEqual(report["downloaded"], [ref["asset_ref"]])
        self.assertEqual(len(report["failures"]), 1)
        self.assertEqual((fresh / ref["asset_ref"]).read_bytes(), blob)
        self.client.upload_external_assets(
            "big", result2.manifest, self.local)
        retry = self.client.download_external_assets(
            "big", result2.manifest, fresh)
        self.assertEqual(retry["skipped"], [ref["asset_ref"]])
        self.assertEqual(len(retry["downloaded"]), 1)
        self.assertEqual(
            rehydrate_manifest(result2.manifest, fresh), manifest2)
        self.assert_no_temp_leftovers()

    def test_external_endpoints_require_auth(self):
        self.client.create_project(name="Big Demo", id="big")
        anon = SyncClient(self.base)
        for call in (lambda: anon.list_asset_files("big"),
                     lambda: anon.asset_file_status(
                         "big", "assets/" + "0" * 64 + ".bin"),
                     lambda: anon.download_asset_to_file(
                         "big", "assets/" + "0" * 64 + ".bin",
                         Path(self.tmp.name) / "x.bin")):
            with self.assertRaises(SyncClientError) as ctx:
                call()
            self.assertEqual(ctx.exception.status, 401)

    def test_upload_preflight_rejects_corrupt_local_before_sending(self):
        manifest = manifest_with(
            [cel_asset("a1", [os.urandom(90_000)])])
        result = externalize_manifest(manifest, self.local)
        self.client.create_project(name="Big Demo", id="big")
        (self.local / result.refs[0]["asset_ref"]).write_bytes(
            b"tampered")
        with self.assertRaises(SyncClientError):
            self.client.upload_external_assets(
                "big", result.manifest, self.local)
        self.assertEqual(self.client.list_asset_files("big")["files"],
                         [])


if __name__ == "__main__":
    unittest.main()
