"""Streaming request-body regressions for the XSX sync server.

Run: python3 -m unittest tests.test_sync_streaming -v
Pins: bodies stream in bounded chunks under a hard cap enforced
during the read (declared oversize rejected before any byte is
read, a chunk crossing the cap never reaches the sink), assets
stream to a temp file that is cleaned up on every failure path,
cheap validation (auth, sha header, project, path) happens before
the body is read, a stalled body times out, downloads/listings
hash and send in chunks, and the bearer token never appears in
error bodies or journals.
"""
import hashlib
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'platform' / 'sync'))

import xsx_sync.server as server_module  # noqa: E402
from xsx_sync.client import SyncClient  # noqa: E402
from xsx_sync.server import SyncError, serve, stream_request_body  # noqa: E402


class FakeRfile:
    def __init__(self, data=b"", greedy=0):
        self.data = data
        self.greedy = greedy
        self.read_sizes = []

    def read(self, size):
        self.read_sizes.append(size)
        if self.greedy:
            return b"x" * (size + self.greedy)
        chunk, self.data = self.data[:size], self.data[size:]
        return chunk


class StreamCoreTests(unittest.TestCase):
    def test_declared_oversize_rejected_before_any_read(self):
        rfile = FakeRfile(b"x" * 100)
        sink = []
        with self.assertRaises(SyncError) as ctx:
            stream_request_body(rfile, 101, 100, sink.append)
        self.assertEqual(ctx.exception.status, 413)
        self.assertEqual(rfile.read_sizes, [])
        self.assertEqual(sink, [])

    def test_chunk_crossing_cap_never_reaches_sink(self):
        # Peer sends more than declared/asked: the crossing chunk is
        # rejected whole, so sink bytes stay within the cap.
        rfile = FakeRfile(greedy=10)
        sink = []
        with self.assertRaises(SyncError) as ctx:
            stream_request_body(rfile, 50, 50, sink.append)
        self.assertEqual(ctx.exception.status, 413)
        self.assertEqual(sink, [])

    def test_bounded_chunks_and_exact_limit(self):
        data = bytes(range(256)) * 800  # 204800 bytes
        rfile = FakeRfile(data)
        sink = []
        with mock.patch.object(server_module, "BODY_CHUNK_BYTES", 1024):
            total = stream_request_body(rfile, len(data), len(data),
                                        sink.append)
        self.assertEqual(total, len(data))
        self.assertEqual(b"".join(sink), data)
        self.assertTrue(all(s <= 1024 for s in rfile.read_sizes))
        self.assertGreater(len(rfile.read_sizes), 100)

    def test_truncated_body_is_400(self):
        rfile = FakeRfile(b"short")
        with self.assertRaises(SyncError) as ctx:
            stream_request_body(rfile, 100, 1000, lambda c: None)
        self.assertEqual(ctx.exception.status, 400)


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

    def assert_no_temp_leftovers(self):
        leftovers = [p for p in self.root.rglob("*.tmp-*") if p.is_file()]
        self.assertEqual(leftovers, [])

    def raw_exchange(self, request: bytes, shutdown_write=False):
        """Send raw bytes, read one response (by Content-Length, so
        an early error returns without the body ever being sent)."""
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=5) as sock:
            sock.sendall(request)
            if shutdown_write:
                sock.shutdown(socket.SHUT_WR)
            data = b""
            while True:
                if b"\r\n\r\n" in data:
                    head, body = data.split(b"\r\n\r\n", 1)
                    length = 0
                    for line in head.split(b"\r\n")[1:]:
                        if line.lower().startswith(b"content-length:"):
                            length = int(line.split(b":", 1)[1])
                    if len(body) >= length:
                        status = int(head.split(b" ", 2)[1])
                        return status, head, body[:length]
                chunk = sock.recv(65536)
                if not chunk:
                    self.fail(f"connection closed, got: {data!r}")
                data += chunk

    def asset_request(self, path, length, sha="0" * 64, auth=True,
                      body=b""):
        lines = [f"PUT /v1/projects/demo/assets/{path} HTTP/1.1",
                 "Host: 127.0.0.1", f"Content-Length: {length}",
                 f"X-Sha256: {sha}"]
        if auth:
            lines.append(f"Authorization: Bearer {self.client.token}")
        return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


class StreamingServerTests(ServerCase):
    def test_asset_upload_streams_round_trip_and_cleans_temp(self):
        data = (b"xsx-streaming-" * 200_000) + b"tail"  # ~3 MB
        result = self.client.upload_asset(
            "demo", "tex/big.bin", data, asset_id="big", kind="texture")
        self.assertEqual(result["size"], len(data))
        self.assertEqual(result["sha256"],
                         hashlib.sha256(data).hexdigest())
        self.assertEqual((self.project_dir / "tex" / "big.bin")
                         .read_bytes(), data)
        self.assertEqual(self.client.download_asset("demo", "tex/big.bin"),
                         data)
        self.assert_no_temp_leftovers()

    def test_asset_oversize_rejected_early_no_temp_no_token_leak(self):
        with mock.patch.object(server_module, "MAX_ASSET_BYTES", 1024):
            status, _head, body = self.raw_exchange(
                self.asset_request("big.bin", 2048, body=b"x" * 10))
        self.assertEqual(status, 413)  # answered before body sent
        self.assertNotIn(self.client.token.encode(), body)
        self.assertFalse((self.project_dir / "big.bin").exists())
        self.assert_no_temp_leftovers()
        self.assertTrue(self.client.health()["ok"])  # still responsive

    def test_unauthenticated_asset_rejected_before_body(self):
        status, _head, _body = self.raw_exchange(
            self.asset_request("big.bin", 10_000_000, auth=False))
        self.assertEqual(status, 401)
        self.assert_no_temp_leftovers()

    def test_bad_sha_and_unknown_project_rejected_before_body(self):
        status, _h, _b = self.raw_exchange(
            self.asset_request("big.bin", 100_000, sha="not-hex"))
        self.assertEqual(status, 400)
        request = self.asset_request("big.bin", 100_000).replace(
            b"/projects/demo/", b"/projects/nope/")
        status, _h, _b = self.raw_exchange(request)
        self.assertEqual(status, 404)
        self.assert_no_temp_leftovers()

    def test_sha_mismatch_422_nothing_stored_no_temp(self):
        data = b"hello asset"
        status, _head, body = self.raw_exchange(
            self.asset_request("a.bin", len(data), sha="0" * 64,
                               body=data))
        self.assertEqual(status, 422)
        self.assertNotIn(self.client.token.encode(), body)
        self.assertFalse((self.project_dir / "a.bin").exists())
        self.assert_no_temp_leftovers()

    def test_truncated_asset_400_no_temp(self):
        sha = hashlib.sha256(b"x" * 1000).hexdigest()
        status, _head, _body = self.raw_exchange(
            self.asset_request("a.bin", 1000, sha=sha, body=b"x" * 10),
            shutdown_write=True)
        self.assertEqual(status, 400)
        self.assertFalse((self.project_dir / "a.bin").exists())
        self.assert_no_temp_leftovers()

    def test_json_oversize_rejected_early(self):
        request = (
            "POST /v1/projects HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            "Content-Length: 4096\r\nContent-Type: application/json\r\n"
            f"Authorization: Bearer {self.client.token}\r\n\r\n"
        ).encode() + b'{"name": "x"'
        with mock.patch.object(server_module, "MAX_JSON_BYTES", 1024):
            status, _head, body = self.raw_exchange(request)
        self.assertEqual(status, 413)
        self.assertNotIn(self.client.token.encode(), body)
        self.assertTrue(self.client.health()["ok"])

    def test_slow_drip_body_times_out_and_cleans_temp(self):
        sha = hashlib.sha256(b"x" * 1000).hexdigest()
        with mock.patch.object(server_module,
                               "BODY_READ_TIMEOUT_SECONDS", 0.3):
            status, _head, _body = self.raw_exchange(
                self.asset_request("a.bin", 1000, sha=sha,
                                   body=b"x" * 10))
        self.assertEqual(status, 408)
        self.assertFalse((self.project_dir / "a.bin").exists())
        self.assert_no_temp_leftovers()

    def test_downloads_and_listings_hash_large_files(self):
        data = bytes(range(256)) * 2000  # 512000 bytes, > chunk size
        exports = self.project_dir / "exports"
        exports.mkdir(exist_ok=True)
        (exports / "big.bin").write_bytes(data)
        (exports / "frame_001.png").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        listing = {e["path"]: e
                   for e in self.client.list_exports("demo")["exports"]}
        self.assertEqual(listing["big.bin"]["sha256"], digest)
        self.assertEqual(listing["big.bin"]["size"], len(data))
        self.assertEqual(self.client.download_export("demo", "big.bin"),
                         data)
        frames = self.client.preview_frames("demo")["frames"]
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["sha256"], digest)
        self.assertEqual(
            self.client.download_preview_frame(frames[0]["download_path"]),
            data)

    def test_token_never_in_journals(self):
        self.client.upload_asset("demo", "a.bin", b"data")
        for journal in self.root.rglob("journal.log"):
            self.assertNotIn(self.client.token,
                             journal.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
