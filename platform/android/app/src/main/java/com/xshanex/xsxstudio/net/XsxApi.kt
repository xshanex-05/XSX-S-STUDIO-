package com.xshanex.xsxstudio.net

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.InputStream

/**
 * The ONLY place that knows the sync-server wire contract.
 * UI code depends on this interface, never on URLs or JSON shapes
 * beyond Models.kt. The contract is the real server's
 * (platform/sync/xsx_sync/server.py), all endpoints under /v1:
 *
 *   POST /v1/pair    {code, client_id, device_name}
 *                    -> {token, client_id, expires_at}
 *   GET  /v1/health  -> {ok, service, version, mode,
 *                        manifest_version, client_id, projects}
 *   POST /v1/auth/revoke -> {revoked}
 *   GET  /v1/projects -> {projects:[{id,name,dimension,revision,
 *                        vector,updated_at,content_hash,status}]}
 *   POST /v1/projects {name, dimension?, fps?, duration?} (or {id, manifest})
 *                    -> 201 {id, revision, vector, updated_at,
 *                            updated_by, manifest}
 *   GET  /v1/projects/{id} -> same project payload
 *   GET  /v1/projects/{id}/sync?since=N
 *                    -> {id, revision, vector, up_to_date:true}
 *                       or project payload + up_to_date:false
 *   PUT  /v1/projects/{id}/sync {base_revision, manifest}
 *                    -> project payload | 409 conflict (below)
 *   POST /v1/projects/{id}/patch {base_revision, ops:[Edit]}
 *                    -> project payload | 409 conflict
 *        409 body: {error, conflict_id, server_revision,
 *                   server_manifest, client_manifest, vector}
 *   GET  /v1/projects/{id}/assets -> {assets:[manifest asset entries]}
 *   PUT  /v1/projects/{id}/assets/{path}?asset_id=&kind=
 *        raw bytes + X-Sha256 header -> {path, sha256, size, revision?}
 *   GET  /v1/projects/{id}/assets/{path} -> raw bytes, X-Sha256 header
 *   POST /v1/projects/{id}/renders {kind, frame_start, frame_end,
 *        scene?, blend_path?} -> 202 job (no wrapper)
 *   GET  /v1/projects/{id}/renders -> {renders:[job]}
 *   GET  /v1/projects/{id}/renders/{job} -> job
 *   POST /v1/projects/{id}/renders/{job}/cancel -> job
 *   GET  /v1/projects/{id}/exports -> {exports:[{path, size, sha256}]}
 *   GET  /v1/projects/{id}/exports/{path} -> raw bytes, X-Sha256 header
 *   GET  /v1/projects/{id}/preview/frames
 *        -> {project_id, fps, frames:[{source, path, download_path,
 *                                      size, sha256}]}  (PNG only)
 *   GET  /v1/projects/{id}/preview/file/{exports|renders}/{path}
 *        -> PNG bytes, X-Sha256 header (the frames' download_path)
 *
 * Auth: Authorization: Bearer <token> on EVERYTHING except
 * POST /v1/pair — health included. Errors are {error: "..."}.
 * Transport: https by default; cleartext http only to a private
 * LAN host after explicit per-origin opt-in (see ServerUrl). The
 * token is never sent to a public cleartext host or to any origin
 * other than the paired workstation.
 * Renders/exports are per-project on the server; renders() and
 * exports() here aggregate across projects for the tab UI.
 * All methods are blocking; call from a background thread.
 */
interface XsxApi {
    fun pair(code: String, deviceName: String): JSONObject
    fun health(): JSONObject
    fun revoke()
    fun projects(): List<ProjectSummary>
    fun createProject(name: String, dimension: String = "3d",
                      fps: Double = 24.0, duration: Double = 4.0): ProjectDetail
    fun project(id: String): ProjectDetail
    fun pull(id: String, sinceRevision: Long): SyncResult
    /** Draft edits go as patch ops when present (the server applies
     *  and re-hashes); with no edits — or with phone-local shot
     *  add/delete edits, which have no patch op — the edited
     *  manifest itself is PUT (content_hash stripped, server
     *  recomputes). Either way a stale base revision is a 409
     *  conflict, never a silent overwrite. */
    fun push(id: String, baseRevision: Long, manifest: JSONObject,
             edits: List<Edit>): SyncResult
    fun assets(projectId: String): List<JSONObject>
    fun uploadAsset(projectId: String, path: String, assetId: String?,
                    kind: String, bytes: ByteArray): JSONObject
    /** Streamed variant for media import: [file] is uploaded in
     *  chunks with fixed-length streaming, never loaded whole into
     *  memory. [sha256] must be the hex digest of [file] (the
     *  server rejects a mismatch with 422 and stores nothing). */
    fun uploadAssetFile(projectId: String, path: String,
                        assetId: String?, kind: String,
                        file: File, sha256: String): JSONObject
    fun downloadAsset(projectId: String, path: String, dest: File): String
    fun startRender(projectId: String, kind: String,
                    frameStart: Int, frameEnd: Int): RenderJob
    fun renders(projectId: String): List<RenderJob>
    fun renders(): List<RenderJob>
    fun render(projectId: String, jobId: String): RenderJob
    fun cancelRender(projectId: String, jobId: String): RenderJob
    fun exports(projectId: String): List<ExportItem>
    fun exports(): List<ExportItem>
    /** PNG frames from the project's exports list (fps from manifest). */
    fun exportFrames(projectId: String): Pair<Double, List<FrameRef>>
    fun previewFrames(projectId: String): Pair<Double, List<FrameRef>>
    /** Download to [dest]; verifies the X-Sha256 header and, when
     *  given, [expectedSha256]. A mismatch deletes the file and
     *  throws — a corrupt download is never kept. */
    fun download(path: String, dest: File, expectedSha256: String? = null)
    fun openStream(path: String): InputStream
    fun absolute(path: String): String
}

internal fun JSONArray?.toObjectList(): List<JSONObject> {
    if (this == null) return emptyList()
    return (0 until length()).mapNotNull { optJSONObject(it) }
}
