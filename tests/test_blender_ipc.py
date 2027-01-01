"""Authenticated Blender IPC protocol tests (plain python, no bpy).

Run: python3 -m unittest tests.test_blender_ipc
(or python3 tests/test_blender_ipc.py from the repo root)

The protocol module exists twice by design -- xsx/blender_ipc.py for
the desktop and studio_addon/xsx_studio/ipc_protocol.py vendored into
the standalone Blender add-on.  These tests load both by file path
(so neither xsx/__init__ nor bpy is imported), assert they stay
byte-identical, and prove a client from one copy talks to a server
from the other.  The real add-on side is covered headlessly by
tests/test_blender_ipc_addon.py under `blender -b`.
"""
import hashlib
import hmac
import importlib.util
import json
import os
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP_COPY = ROOT / "xsx" / "blender_ipc.py"
ADDON_COPY = ROOT / "studio_addon" / "xsx_studio" / "ipc_protocol.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ipc = load("xsx_blender_ipc_desktop", DESKTOP_COPY)
addon_ipc = load("xsx_blender_ipc_addon", ADDON_COPY)


class FakeBlender:
    """Handler standing in for desktop_ipc.execute_command."""

    def __init__(self):
        self.calls = []
        self.selection = []
        self.render_state = "idle"
        self._cancel = threading.Event()

    def __call__(self, command, params):
        self.calls.append((command, params))
        if command == "ping":
            return {"pong": True}
        if command == "status":
            return {"project_name": "Fake", "render": self.render_state}
        if command == "selection.set":
            self.selection = list(params["names"])
            return {"names": self.selection, "active": params.get("active")}
        if command == "selection.get":
            return {"names": self.selection, "active": None}
        if command == "render.start":
            self.render_state = "running"
            self._cancel.clear()
            # Block like a real background render until cancelled.
            while not self._cancel.wait(0.01):
                pass
            self.render_state = "cancelled"
            return {"state": "cancelled"}
        if command == "render.cancel":
            self._cancel.set()
            return {"state": "cancelling"}
        if command == "render.status":
            return {"state": self.render_state}
        if command == "project.open":
            raise ipc.IPCError("project file not found: %s" % params["path"],
                               code="not_found")
        return {"command": command, "params": params}


class ServerFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.session_path = os.path.join(self.tmp.name, "session.json")
        self.fake = FakeBlender()
        self.server = ipc.BlenderIPCServer(
            self.fake, session_path=self.session_path).start()
        self.addCleanup(self.server.stop)

    def client(self, module=ipc, token=None):
        client = module.BlenderIPCClient(
            "127.0.0.1", self.server.port,
            token if token is not None else self.server.token)
        self.addCleanup(client.close)
        return client


class CopyParityTests(unittest.TestCase):
    def test_copies_byte_identical(self):
        self.assertEqual(DESKTOP_COPY.read_bytes(), ADDON_COPY.read_bytes(),
                         "edit both protocol copies together")

    def test_command_allowlist_complete(self):
        self.assertEqual(ipc.COMMANDS, addon_ipc.COMMANDS)
        for command in ("ping", "status", "project.open", "project.save",
                        "project.reload", "selection.get", "selection.set",
                        "sync.get_state", "sync.apply_state",
                        "render.start", "render.status", "render.cancel",
                        "recovery.status", "recovery.restore"):
            self.assertIn(command, ipc.COMMANDS)
        # No code-execution passthrough, ever.
        for forbidden in ("eval", "exec", "python", "operator",
                          "run_code", "shell"):
            self.assertNotIn(forbidden, ipc.COMMANDS)


class AuthTests(ServerFixture):
    def test_wrong_token_refused_and_no_command_runs(self):
        bad = self.client(token=ipc.generate_session_token())
        with self.assertRaises(ipc.IPCAuthError):
            bad.connect()
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.server.auth_failures, 1)
        # Server still serves the real token afterwards.
        self.assertTrue(self.client().ping()["pong"])

    def test_unauthenticated_request_frame_gets_nothing(self):
        raw = socket.create_connection(("127.0.0.1", self.server.port),
                                       timeout=5)
        self.addCleanup(raw.close)
        challenge = ipc.read_frame(raw)
        self.assertEqual(challenge["type"], "challenge")
        # Skip auth, send a command directly.
        ipc.write_frame(raw, {"type": "request", "id": 1,
                              "command": "status", "params": {}})
        reply = ipc.read_frame(raw)
        self.assertEqual(reply["type"], "error")
        self.assertEqual(reply["error"]["code"], "unauthorized")
        self.assertEqual(self.fake.calls, [])

    def test_token_never_on_wire(self):
        # Capture the auth frame: it must carry an HMAC proof, and the
        # token string must not appear anywhere in it.
        raw = socket.create_connection(("127.0.0.1", self.server.port),
                                       timeout=5)
        self.addCleanup(raw.close)
        challenge = ipc.read_frame(raw)
        proof = hmac.new(self.server.token.encode(),
                         challenge["nonce"].encode(),
                         hashlib.sha256).hexdigest()
        frame = ipc.encode_frame({"type": "auth", "protocol": 1,
                                  "proof": proof})
        self.assertNotIn(self.server.token.encode(), frame)
        raw.sendall(frame)
        self.assertEqual(ipc.read_frame(raw)["type"], "auth_ok")

    def test_garbage_and_oversized_frames_dropped(self):
        for payload in (b"not a frame at all",
                        struct.pack(">I", ipc.MAX_FRAME_BYTES + 1)):
            raw = socket.create_connection(("127.0.0.1", self.server.port),
                                           timeout=5)
            raw.sendall(payload)
            raw.close()
        self.assertTrue(self.client().ping()["pong"])
        self.assertEqual([c for c, _ in self.fake.calls], ["ping"])

    def test_non_loopback_refused_before_bind(self):
        with self.assertRaises(ipc.IPCValidationError):
            ipc.BlenderIPCServer(self.fake, host="0.0.0.0")
        with self.assertRaises(ipc.IPCValidationError):
            ipc.BlenderIPCServer(self.fake, host="192.168.1.10")
        with self.assertRaises(ipc.IPCValidationError):
            ipc.BlenderIPCClient("192.168.1.10", 1234,
                                 ipc.generate_session_token())
        with self.assertRaises(ipc.IPCValidationError):
            ipc.BlenderIPCServer(self.fake, token="short")

    def test_tokens_are_random_per_server(self):
        tokens = {ipc.generate_session_token() for _ in range(50)}
        self.assertEqual(len(tokens), 50)
        self.assertTrue(all(len(t) >= 32 for t in tokens))


class CommandTests(ServerFixture):
    def test_round_trip_and_param_cleaning(self):
        client = self.client()
        result = client.set_selection(["Hero", "Cam"], active="Hero")
        self.assertEqual(result["names"], ["Hero", "Cam"])
        self.assertEqual(client.get_selection()["names"], ["Hero", "Cam"])
        # Smuggled extra keys never reach the handler.
        client.call("status", {"evil": "payload"})
        self.assertEqual(self.fake.calls[-1], ("status", {}))

    def test_cross_copy_client_and_server(self):
        # Desktop client <-> add-on protocol server and vice versa.
        other_fake = FakeBlender()
        other = addon_ipc.BlenderIPCServer(other_fake).start()
        self.addCleanup(other.stop)
        client = ipc.BlenderIPCClient("127.0.0.1", other.port, other.token)
        self.addCleanup(client.close)
        self.assertTrue(client.ping()["pong"])
        addon_client = self.client(module=addon_ipc)
        self.assertTrue(addon_client.ping()["pong"])
        self.assertEqual(sorted(addon_client.commands),
                         sorted(ipc.COMMANDS))

    def test_remote_error_code_preserved(self):
        with self.assertRaises(ipc.IPCRemoteError) as ctx:
            self.client().open_project("/nope/missing.blend")
        self.assertEqual(ctx.exception.code, "not_found")
        self.assertTrue(self.client().ping()["pong"])  # server alive

    def test_handler_crash_is_coded_and_server_survives(self):
        def boom(command, params):
            raise RuntimeError("kaboom")
        server = ipc.BlenderIPCServer(boom).start()
        self.addCleanup(server.stop)
        client = ipc.BlenderIPCClient("127.0.0.1", server.port,
                                      server.token)
        self.addCleanup(client.close)
        with self.assertRaises(ipc.IPCRemoteError) as ctx:
            client.ping()
        self.assertEqual(ctx.exception.code, "handler_error")
        self.assertIn("kaboom", str(ctx.exception))

    def test_render_cancel_from_second_connection(self):
        starter = self.client()
        result = {}

        def run_render():
            result.update(starter.render_start(job_name="preview"))

        thread = threading.Thread(target=run_render)
        thread.start()
        deadline = time.time() + 5
        while self.fake.render_state != "running" and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.fake.render_state, "running")
        self.assertEqual(self.client().render_cancel()["state"],
                         "cancelling")
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result["state"], "cancelled")

    def test_call_timeout(self):
        def slow(command, params):
            time.sleep(2)
            return {}
        server = ipc.BlenderIPCServer(slow).start()
        self.addCleanup(server.stop)
        client = ipc.BlenderIPCClient("127.0.0.1", server.port,
                                      server.token, timeout=0.2)
        self.addCleanup(client.close)
        with self.assertRaises(ipc.IPCTimeoutError):
            client.ping()


class ValidationTests(unittest.TestCase):
    def assert_invalid(self, command, params):
        with self.assertRaises(ipc.IPCValidationError, msg=(command, params)):
            ipc.validate_params(command, params)

    def test_unknown_and_code_commands_rejected(self):
        for command in ("eval", "exec", "python.run", "bpy.ops", ""):
            self.assert_invalid(command, {})

    def test_project_paths(self):
        self.assert_invalid("project.open", {"path": "/tmp/x.py"})
        self.assert_invalid("project.open", {})
        self.assert_invalid("project.save", {"path": "/tmp/x.txt"})
        ok = ipc.validate_params("project.open",
                                 {"path": "/tmp/x.xsx.json", "junk": 1})
        self.assertEqual(ok, {"path": "/tmp/x.xsx.json",
                              "save_current_first": False})

    def test_selection(self):
        self.assert_invalid("selection.set", {"names": "Hero"})
        self.assert_invalid("selection.set", {"names": [123]})
        self.assert_invalid("selection.set",
                            {"names": ["x"] * (ipc.MAX_SELECTION + 1)})

    def test_sync_apply_allowlist(self):
        self.assert_invalid("sync.apply_state",
                            {"state": {"__import__": "os"}})
        self.assert_invalid("sync.apply_state",
                            {"state": {"filepath": "/etc/passwd"}})
        self.assert_invalid("sync.apply_state", {"state": {}})
        self.assert_invalid("sync.apply_state",
                            {"state": {"fps": 9999}})
        self.assert_invalid("sync.apply_state",
                            {"state": {"frame_start": 10, "frame_end": 2}})
        ok = ipc.validate_params(
            "sync.apply_state",
            {"state": {"frame_current": 5, "selection": ["Hero"]},
             "expected_hash": "abc"})
        self.assertEqual(ok["state"]["frame_current"], 5)

    def test_render_params(self):
        self.assert_invalid("render.start", {"job_name": "../escape"})
        self.assert_invalid("render.start",
                            {"frame_start": 9, "frame_end": 1})
        self.assert_invalid("render.start", {"samples": 0})
        self.assert_invalid("render.start", {"kind": "ULTRA"})
        self.assert_invalid("render.start", {"resume": "yes"})
        ok = ipc.validate_params("render.start", {"job_name": "prev"})
        self.assertTrue(ok["resume"])
        self.assertFalse(ok["wait"])

    def test_recovery_params(self):
        self.assert_invalid("recovery.restore", {"path": "/tmp/x.py"})
        ok = ipc.validate_params("recovery.restore", {})
        self.assertEqual(ok, {"force": False})

    def test_frame_cap(self):
        with self.assertRaises(ipc.IPCValidationError):
            ipc.encode_frame({"blob": "x" * (ipc.MAX_FRAME_BYTES + 1)})

    def test_state_hash_stable_and_sensitive(self):
        a = ipc.state_hash({"b": 1, "a": [1, 2]})
        self.assertEqual(a, ipc.state_hash({"a": [1, 2], "b": 1}))
        self.assertNotEqual(a, ipc.state_hash({"a": [1, 2], "b": 2}))


class SessionFileTests(ServerFixture):
    def test_session_file_round_trip_and_permissions(self):
        record = ipc.read_session_file(self.session_path)
        self.assertEqual(record["port"], self.server.port)
        self.assertEqual(record["token"], self.server.token)
        self.assertEqual(record["host"], "127.0.0.1")
        if os.name == "posix":
            mode = stat.S_IMODE(os.stat(self.session_path).st_mode)
            self.assertEqual(mode, 0o600)
        # Atomic write leaves no temp file behind.
        self.assertEqual(os.listdir(self.tmp.name), ["session.json"])
        client = ipc.BlenderIPCClient.from_session_file(self.session_path)
        self.addCleanup(client.close)
        self.assertTrue(client.ping()["pong"])

    def test_tampered_session_file_rejected(self):
        for mutate in (
                lambda r: r.update(host="203.0.113.9"),
                lambda r: r.update(protocol=999),
                lambda r: r.update(token="short"),
                lambda r: r.update(format="something-else")):
            with open(self.session_path) as handle:
                record = json.load(handle)
            # Restore the valid record first, then apply one tamper.
            record.update(host="127.0.0.1", protocol=ipc.PROTOCOL_VERSION,
                          token=self.server.token,
                          format="xsx-blender-session")
            mutate(record)
            with open(self.session_path, "w") as handle:
                json.dump(record, handle)
            with self.assertRaises(ipc.IPCValidationError):
                ipc.read_session_file(self.session_path)

    def test_recover_after_blender_restart(self):
        client = ipc.BlenderIPCClient.from_session_file(self.session_path)
        self.addCleanup(client.close)
        self.assertTrue(client.ping()["pong"])
        old_token, old_session = self.server.token, client.session_id
        # Blender crashes/restarts: new server, new token, same
        # session file location.
        self.server.stop()
        self.assertFalse(os.path.exists(self.session_path))
        restarted = ipc.BlenderIPCServer(
            FakeBlender(), session_path=self.session_path).start()
        self.addCleanup(restarted.stop)
        self.assertNotEqual(restarted.token, old_token)
        new_session = client.recover()
        self.assertNotEqual(new_session, old_session)
        self.assertTrue(client.ping()["pong"])
        # The old token is dead.
        stale = ipc.BlenderIPCClient("127.0.0.1", restarted.port, old_token)
        self.addCleanup(stale.close)
        with self.assertRaises(ipc.IPCAuthError):
            stale.connect()

    def test_stop_removes_session_file_and_closes_port(self):
        port = self.server.port
        self.server.stop()
        self.assertFalse(os.path.exists(self.session_path))
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=2)


class LaunchCommandTests(unittest.TestCase):
    def test_launch_command_has_no_token(self):
        launch = ipc.build_blender_launch_command(
            "/opt/blender/blender", "/repo/studio_addon",
            session_path="/tmp/xsx/session.json",
            project_path="/work/hero.blend")
        argv = launch["argv"]
        self.assertEqual(argv[0], "/opt/blender/blender")
        self.assertIn("/work/hero.blend", argv)
        expr = argv[argv.index("--python-expr") + 1]
        self.assertIn("xsx_studio.register()", expr)
        self.assertIn("desktop_ipc.start_server", expr)
        self.assertEqual(launch["env"]["XSX_BLENDER_SESSION"],
                         "/tmp/xsx/session.json")
        background = ipc.build_blender_launch_command(
            "blender", "/repo/studio_addon", background=True)
        self.assertIn("-b", background["argv"])


if __name__ == "__main__":
    unittest.main()
