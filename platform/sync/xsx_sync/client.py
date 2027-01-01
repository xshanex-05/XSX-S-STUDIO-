"""Tiny stdlib client for the XSX sync server (scripts / Windows).

Android uses the same REST contract natively; see
docs/XSX-CROSS-PLATFORM.md for the endpoint table."""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from typing import Any, Optional


class SyncClientError(Exception):
    def __init__(self, status: int, payload: Any):
        super().__init__(f"HTTP {status}: {payload}")
        self.status = status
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
