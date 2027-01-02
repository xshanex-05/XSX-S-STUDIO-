"""Tiny stdlib client for the XSX sync server (scripts / Windows).

Android uses the same REST contract natively; see
docs/XSX-CROSS-PLATFORM.md for the endpoint table.

Large projects: externalize binary blobs out of the manifest first
(``xsx/project_assets.py`` -- cel layers become
``assets/<sha256>.bin`` files referenced by small ref dicts, so the
JSON manifest stays far under the server's 16 MiB cap), then
:meth:`SyncClient.push_with_external_assets` uploads only the asset
files the server does not already have hash-verified (streamed from
disk, never loaded whole) and pushes the manifest;
:meth:`SyncClient.pull_with_external_assets` is the inverse.
Both are safely retryable: re-running skips present, verified files
on either side, and an interrupted transfer leaves no partial file
behind (server temp + atomic move; client temp + atomic rename)."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

_CHUNK = 256 * 1024
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def external_asset_refs(data: Any) -> list[dict]:
    """Distinct external-asset refs in a manifest/project dict (or a
    ready-made refs list), sorted by path.  Mirrors the ref contract
    of ``xsx/project_assets.py`` without importing it, so this client
    stays standalone on a bare Python install."""
    if isinstance(data, list) and data and all(
            isinstance(item, dict) and "asset_ref" in item
            for item in data):
        candidates: Any = data
        found: dict[str, dict] = {}
        for ref in candidates:
            _check_ref(ref)
            found[ref["asset_ref"]] = dict(ref)
        return [found[key] for key in sorted(found)]
    found = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "asset_ref" in node:
                _check_ref(node)
                found[node["asset_ref"]] = dict(node)
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return [found[key] for key in sorted(found)]


def _check_ref(ref: Any) -> None:
    sha = ref.get("sha256") if isinstance(ref, dict) else None
    size = ref.get("size") if isinstance(ref, dict) else None
    if not isinstance(ref, dict) \
            or not isinstance(ref.get("asset_ref"), str) \
            or not isinstance(sha, str) or not _SHA_RE.match(sha) \
            or ref["asset_ref"] != f"assets/{sha}.bin" \
            or isinstance(size, bool) or not isinstance(size, int) \
            or size < 0 or not isinstance(ref.get("kind"), str) \
            or ref.get("encoding") not in ("base64", "bytes"):
        raise ValueError(f"malformed external asset ref: {ref!r}")


def _atomic_replace(tmp: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, target)
    try:
        dir_fd = os.open(str(target.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


class SyncClientError(Exception):
    def __init__(self, status: int, payload: Any):
        super().__init__(f"HTTP {status}: {payload}")
        self.status = status
        # Server error bodies are JSON ({"error": ..., plus e.g.
        # "missing_assets" / "server_revision" on 422/409); parse
        # them so callers can act on the fields, not the text.
        if isinstance(payload, (bytes, str)):
            try:
                parsed = json.loads(payload)
            except (ValueError, UnicodeDecodeError):
                parsed = None
            if isinstance(parsed, dict):
                payload = parsed
            elif isinstance(payload, bytes):
                payload = payload.decode("utf-8", "replace")
        self.payload = payload


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: urllib would re-send the
    Authorization header to the redirect target, leaking the bearer
    token cross-origin.  Matches Android's
    instanceFollowRedirects=false; a 3xx surfaces as an error."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SyncClient:
    def __init__(self, base_url: str, token: Optional[str] = None,
                 timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def _request(self, method: str, path: str, body: Any = None,
                 raw: Optional[bytes] = None,
                 headers: Optional[dict] = None) -> tuple[int, bytes, dict]:
        data = raw
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        if self.token:
            hdrs["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(
            self.base_url + path, data=data, headers=hdrs, method=method)
        try:
            with self._opener.open(request,
                                   timeout=self.timeout) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as exc:
            raise SyncClientError(exc.code, exc.read().decode(
                "utf-8", "replace")) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SyncClientError(0, f"offline/unreachable: {exc}") from exc

    def _json(self, method: str, path: str,
              body: Any = None) -> dict:
        _, raw, _ = self._request(method, path, body=body)
        return json.loads(raw.decode()) if raw else {}

    def pair(self, code: str, client_id: str,
             device_name: str = "") -> dict:
        result = self._json("POST", "/v1/pair",
                            {"code": code, "client_id": client_id,
                             "device_name": device_name})
        self.token = result["token"]
        return result

    def health(self) -> dict:
        return self._json("GET", "/v1/health")

    def list_projects(self) -> dict:
        return self._json("GET", "/v1/projects")

    def create_project(self, **body: Any) -> dict:
        return self._json("POST", "/v1/projects", body)

    def open_project(self, project_id: str) -> dict:
        return self._json("GET", f"/v1/projects/{project_id}")

    def pull(self, project_id: str,
             since: Optional[int] = None) -> dict:
        suffix = f"?since={since}" if since is not None else ""
        return self._json("GET", f"/v1/projects/{project_id}/sync{suffix}")

    def push(self, project_id: str, base_revision: int,
             manifest: dict) -> dict:
        return self._json("PUT", f"/v1/projects/{project_id}/sync",
                          {"base_revision": base_revision,
                           "manifest": manifest})

    def patch(self, project_id: str, base_revision: int,
              ops: list[dict]) -> dict:
        return self._json("POST", f"/v1/projects/{project_id}/patch",
                          {"base_revision": base_revision, "ops": ops})

    def upload_asset(self, project_id: str, path: str, data: bytes,
                     asset_id: Optional[str] = None,
                     kind: str = "other") -> dict:
        query = f"?kind={kind}" + (f"&asset_id={asset_id}"
                                   if asset_id else "")
        _, raw, _ = self._request(
            "PUT", f"/v1/projects/{project_id}/assets/{path}{query}",
            raw=data,
            headers={"X-Sha256": hashlib.sha256(data).hexdigest(),
                     "Content-Type": "application/octet-stream"})
        return json.loads(raw.decode())

    def download_asset(self, project_id: str, path: str) -> bytes:
        _, raw, _ = self._request(
            "GET", f"/v1/projects/{project_id}/assets/{path}")
        return raw

    # -- external asset files (streaming, resumable) -----------------
    def list_asset_files(self, project_id: str) -> dict:
        """Asset files on the server under ``assets/`` with size +
        sha256 -- the diff base for skipping present uploads."""
        return self._json("GET",
                          f"/v1/projects/{project_id}/asset-files")

    def asset_file_status(self, project_id: str,
                          path: str) -> Optional[dict]:
        """HEAD probe: ``{"path", "sha256", "size"}`` when the file
        is present on the server, ``None`` when it is not."""
        try:
            _, _, headers = self._request(
                "HEAD", f"/v1/projects/{project_id}/assets/{path}")
        except SyncClientError as exc:
            if exc.status == 404:
                return None
            raise
        lowered = {k.lower(): v for k, v in headers.items()}
        return {"path": path,
                "sha256": lowered.get("x-sha256"),
                "size": int(lowered.get("content-length") or 0)}

    def upload_asset_file(self, project_id: str, path: str,
                          local_path: Path | str,
                          expected_sha256: Optional[str] = None,
                          kind: str = "other") -> dict:
        """Stream a local file to the asset endpoint in bounded
        chunks (never loaded whole).  The local file is hashed first
        and checked against ``expected_sha256`` when given, so a
        corrupt local copy fails before any bytes are sent; the
        server re-verifies the sha and atomically moves the upload
        into place, so an interrupted upload never corrupts the
        previous server file.  No ``asset_id`` is sent: external
        assets must not bump the project revision per file."""
        local = Path(local_path)
        digest, size = _sha256_file(local)
        if expected_sha256 and digest != expected_sha256:
            raise SyncClientError(
                0, f"local asset corrupt: {local} sha256 {digest}, "
                   f"expected {expected_sha256}; nothing uploaded")
        parsed = urllib.parse.urlparse(self.base_url)
        prefix = parsed.path.rstrip("/")
        quoted = "/".join(urllib.parse.quote(part, safe="")
                          for part in path.split("/"))
        target = (f"{prefix}/v1/projects/"
                  f"{urllib.parse.quote(project_id, safe='')}"
                  f"/assets/{quoted}?kind="
                  f"{urllib.parse.quote(kind, safe='')}")
        conn_cls = http.client.HTTPSConnection \
            if parsed.scheme == "https" else http.client.HTTPConnection
        conn = conn_cls(parsed.hostname, parsed.port,
                        timeout=self.timeout)
        headers = {"Content-Type": "application/octet-stream",
                   "Content-Length": str(size),
                   "X-Sha256": digest}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            conn.putrequest("PUT", target)
            for key, value in headers.items():
                conn.putheader(key, value)
            conn.endheaders()
            try:
                with open(local, "rb") as handle:
                    while True:
                        chunk = handle.read(_CHUNK)
                        if not chunk:
                            break
                        conn.send(chunk)
            except OSError:
                # The server may have rejected before reading the
                # body (401/404/413): surface its status instead of
                # masking it as a broken pipe, when it sent one.
                try:
                    resp = conn.getresponse()
                    raw = resp.read()
                except (OSError, http.client.HTTPException):
                    raise
                if resp.status >= 300:
                    raise SyncClientError(resp.status, raw)
                raise
            resp = conn.getresponse()
            raw = resp.read()
        except (OSError, http.client.HTTPException) as exc:
            raise SyncClientError(
                0, f"offline/unreachable during upload: {exc}") from exc
        finally:
            conn.close()
        if resp.status >= 300:
            raise SyncClientError(
                resp.status, raw.decode("utf-8", "replace"))
        return json.loads(raw.decode()) if raw else {}

    def download_asset_to_file(self, project_id: str, path: str,
                               local_path: Path | str,
                               expected_sha256: Optional[str] = None,
                               expected_size: Optional[int] = None
                               ) -> dict:
        """Stream an asset download to ``local_path`` atomically:
        chunks land in a temp file beside the target, size + sha256
        are verified (against the ref and the server's X-Sha256
        header), then ``os.replace``.  Any failure deletes the temp
        and leaves a previous local file untouched."""
        local = Path(local_path)
        local.parent.mkdir(parents=True, exist_ok=True)
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(
            f"{self.base_url}/v1/projects/{project_id}/assets/{path}",
            headers=headers, method="GET")
        tmp = local.with_name(local.name + ".tmp-" + uuid.uuid4().hex)
        digest = hashlib.sha256()
        size = 0
        try:
            try:
                resp = self._opener.open(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                raise SyncClientError(
                    exc.code,
                    exc.read().decode("utf-8", "replace")) from exc
            except (urllib.error.URLError, TimeoutError,
                    OSError) as exc:
                raise SyncClientError(
                    0, f"offline/unreachable: {exc}") from exc
            with resp, open(tmp, "wb") as handle:
                server_sha = resp.headers.get("X-Sha256")
                while True:
                    chunk = resp.read(_CHUNK)
                    if not chunk:
                        break
                    digest.update(chunk)
                    size += len(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            actual = digest.hexdigest()
            for label, expected in (("ref", expected_sha256),
                                    ("server header", server_sha)):
                if expected and actual != expected:
                    raise SyncClientError(
                        0, f"downloaded asset corrupt: {path} sha256 "
                           f"{actual}, {label} says {expected}; "
                           f"local file left untouched")
            if expected_size is not None and size != expected_size:
                raise SyncClientError(
                    0, f"downloaded asset corrupt: {path} is {size} "
                       f"bytes, ref says {expected_size}; local file "
                       f"left untouched")
            _atomic_replace(tmp, local)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return {"path": path, "local_path": str(local),
                "sha256": digest.hexdigest(), "size": size}

    def _with_retries(self, fn: Callable[[], Any], retries: int,
                      retry_delay: float) -> Any:
        """Retry transient failures (offline, timeout, 429, 5xx).
        Asset transfers are idempotent -- content-addressed upload
        is an atomic replace of identical bytes, download is an
        atomic rename -- so retrying can never corrupt state."""
        attempt = 0
        while True:
            try:
                return fn()
            except SyncClientError as exc:
                attempt += 1
                transient = exc.status == 0 or exc.status in (408, 429) \
                    or exc.status >= 500
                if not transient or attempt > retries:
                    raise
                if retry_delay:
                    time.sleep(retry_delay)

    def upload_external_assets(self, project_id: str, manifest: Any,
                               asset_root: Path | str,
                               retries: int = 2,
                               retry_delay: float = 0.0) -> dict:
        """Upload every external asset referenced by ``manifest``
        (or a refs list) that the server does not already have with
        a matching sha256 + size.  All local files are hash-verified
        before the first upload, so a missing/corrupt local asset
        fails the batch before anything is sent.  Per-file failures
        after retries are collected and raised together with the
        partial report in ``SyncClientError.payload["report"]``;
        re-running resumes by skipping what already landed."""
        refs = external_asset_refs(manifest)
        root = Path(asset_root)
        for ref in refs:
            local = root / ref["asset_ref"]
            if not local.is_file():
                raise SyncClientError(
                    0, f"external asset missing locally: "
                       f"{ref['asset_ref']} under {root}; nothing "
                       f"uploaded")
            digest, size = _sha256_file(local)
            if digest != ref["sha256"] or size != ref["size"]:
                raise SyncClientError(
                    0, f"external asset corrupt locally: "
                       f"{ref['asset_ref']} is {size} bytes sha256 "
                       f"{digest}, ref says {ref['size']} bytes "
                       f"sha256 {ref['sha256']}; nothing uploaded")
        present = {}
        for entry in self.list_asset_files(project_id)["files"]:
            present["assets/" + entry["path"]] = entry
            present[entry["path"]] = entry
        report: dict[str, Any] = {"uploaded": [], "skipped": [],
                                  "bytes_uploaded": 0,
                                  "bytes_skipped": 0, "failures": []}
        for ref in refs:
            entry = present.get(ref["asset_ref"])
            if entry and entry.get("sha256") == ref["sha256"] \
                    and entry.get("size") == ref["size"]:
                report["skipped"].append(ref["asset_ref"])
                report["bytes_skipped"] += ref["size"]
                continue
            try:
                self._with_retries(
                    lambda ref=ref: self.upload_asset_file(
                        project_id, ref["asset_ref"],
                        root / ref["asset_ref"],
                        expected_sha256=ref["sha256"],
                        kind=ref["kind"]),
                    retries, retry_delay)
            except SyncClientError as exc:
                report["failures"].append(
                    {"asset_ref": ref["asset_ref"],
                     "status": exc.status, "error": str(exc)})
                continue
            report["uploaded"].append(ref["asset_ref"])
            report["bytes_uploaded"] += ref["size"]
        if report["failures"]:
            error = SyncClientError(
                report["failures"][0]["status"],
                f"{len(report['failures'])} external asset upload(s) "
                f"failed; re-run to resume (present files are "
                f"skipped): {report['failures']}")
            error.payload = {"report": report}
            raise error
        return report

    def download_external_assets(self, project_id: str,
                                 manifest: Any,
                                 asset_root: Path | str,
                                 retries: int = 2,
                                 retry_delay: float = 0.0) -> dict:
        """Download every external asset referenced by ``manifest``
        (or a refs list) that is not already present locally with a
        matching sha256 + size.  Same collect-and-resume failure
        contract as :meth:`upload_external_assets`."""
        refs = external_asset_refs(manifest)
        root = Path(asset_root)
        report: dict[str, Any] = {"downloaded": [], "skipped": [],
                                  "bytes_downloaded": 0,
                                  "bytes_skipped": 0, "failures": []}
        for ref in refs:
            local = root / ref["asset_ref"]
            if local.is_file():
                digest, size = _sha256_file(local)
                if digest == ref["sha256"] and size == ref["size"]:
                    report["skipped"].append(ref["asset_ref"])
                    report["bytes_skipped"] += ref["size"]
                    continue
            try:
                self._with_retries(
                    lambda ref=ref, local=local:
                    self.download_asset_to_file(
                        project_id, ref["asset_ref"], local,
                        expected_sha256=ref["sha256"],
                        expected_size=ref["size"]),
                    retries, retry_delay)
            except SyncClientError as exc:
                report["failures"].append(
                    {"asset_ref": ref["asset_ref"],
                     "status": exc.status, "error": str(exc)})
                continue
            report["downloaded"].append(ref["asset_ref"])
            report["bytes_downloaded"] += ref["size"]
        if report["failures"]:
            error = SyncClientError(
                report["failures"][0]["status"],
                f"{len(report['failures'])} external asset "
                f"download(s) failed; re-run to resume (present "
                f"files are skipped): {report['failures']}")
            error.payload = {"report": report}
            raise error
        return report

    def push_with_external_assets(self, project_id: str,
                                  base_revision: int, manifest: dict,
                                  asset_root: Path | str,
                                  retries: int = 2,
                                  retry_delay: float = 0.0) -> dict:
        """Upload missing external assets, then push the (small,
        externalized) manifest.  A stale ``base_revision`` still
        raises the server's 409 conflict with both revisions
        preserved; the uploaded content-addressed files are harmless
        and make the retry cheaper."""
        assets = self.upload_external_assets(
            project_id, manifest, asset_root, retries=retries,
            retry_delay=retry_delay)
        pushed = self.push(project_id, base_revision, manifest)
        return {"assets": assets, "push": pushed,
                "revision": pushed["revision"]}

    def pull_with_external_assets(self, project_id: str,
                                  asset_root: Path | str,
                                  since: Optional[int] = None,
                                  retries: int = 2,
                                  retry_delay: float = 0.0) -> dict:
        """Pull the manifest, then download any external assets not
        already present locally.  The payload gains an
        ``asset_download`` report; rehydrate with
        ``xsx.project_assets.rehydrate_manifest`` afterwards."""
        payload = self.pull(project_id, since=since)
        if payload.get("up_to_date") or "manifest" not in payload:
            payload["asset_download"] = {
                "downloaded": [], "skipped": [], "bytes_downloaded": 0,
                "bytes_skipped": 0, "failures": []}
            return payload
        payload["asset_download"] = self.download_external_assets(
            project_id, payload["manifest"], asset_root,
            retries=retries, retry_delay=retry_delay)
        return payload

    def create_with_external_assets(self, project_id: str,
                                    manifest: dict,
                                    asset_root: Path | str,
                                    retries: int = 2,
                                    retry_delay: float = 0.0) -> dict:
        """Create a project whose manifest references external
        assets: create minimal (the server rejects a dangling
        manifest), upload the files, push the real manifest at
        revision 1.  If a later step fails the minimal project
        exists and :meth:`push_with_external_assets` resumes it."""
        project = manifest.get("project", manifest) \
            if isinstance(manifest, dict) else {}
        body: dict[str, Any] = {"name": project.get("name") or
                                project_id, "id": project_id}
        for field in ("dimension", "fps", "duration"):
            if isinstance(project.get(field), (str, int, float)) \
                    and not isinstance(project.get(field), bool):
                body[field] = project[field]
        created = self.create_project(**body)
        result = self.push_with_external_assets(
            project_id, created["revision"], manifest, asset_root,
            retries=retries, retry_delay=retry_delay)
        result["created_revision"] = created["revision"]
        return result

    def trigger_render(self, project_id: str, **body: Any) -> dict:
        return self._json("POST", f"/v1/projects/{project_id}/renders",
                          body)

    def get_render(self, project_id: str, job_id: str) -> dict:
        return self._json("GET",
                          f"/v1/projects/{project_id}/renders/{job_id}")

    def cancel_render(self, project_id: str, job_id: str) -> dict:
        return self._json(
            "POST", f"/v1/projects/{project_id}/renders/{job_id}/cancel",
            {})

    def list_assets(self, project_id: str) -> dict:
        return self._json("GET", f"/v1/projects/{project_id}/assets")

    def list_renders(self, project_id: str) -> dict:
        return self._json("GET", f"/v1/projects/{project_id}/renders")

    def preview_frames(self, project_id: str) -> dict:
        return self._json(
            "GET", f"/v1/projects/{project_id}/preview/frames")

    def download_preview_frame(self, download_path: str) -> bytes:
        _, raw, _ = self._request("GET", download_path)
        return raw

    def list_exports(self, project_id: str) -> dict:
        return self._json("GET", f"/v1/projects/{project_id}/exports")

    def download_export(self, project_id: str, path: str) -> bytes:
        _, raw, _ = self._request(
            "GET", f"/v1/projects/{project_id}/exports/{path}")
        return raw
