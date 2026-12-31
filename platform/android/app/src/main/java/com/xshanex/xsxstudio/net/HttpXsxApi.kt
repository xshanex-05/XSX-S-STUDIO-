package com.xshanex.xsxstudio.net

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest

/** HttpURLConnection implementation of the /v1 contract in XsxApi.kt.
 *  [clientId] is this phone's stable id (server requires it at
 *  pairing and records it in the version vector). */
class HttpXsxApi(
    private val baseUrl: String,
    private val clientId: String,
    private val tokenProvider: () -> String?,
) : XsxApi {

    /** One path segment (URLEncoder is form encoding: fix + and *). */
    private fun enc(segment: String): String =
        URLEncoder.encode(segment, "UTF-8")
            .replace("+", "%20").replace("*", "%2A").replace("%7E", "~")
    private fun encPath(path: String): String =
        path.split('/').joinToString("/") { enc(it) }
    private fun projectPath(id: String) = "/v1/projects/" + enc(id)

    override fun absolute(path: String): String =
        if (path.startsWith("http")) path
        else baseUrl.trimEnd('/') + "/" + path.trimStart('/')

    private fun conn(path: String, method: String,
                     auth: Boolean = true): HttpURLConnection {
        val c = URL(absolute(path)).openConnection() as HttpURLConnection
        c.requestMethod = method
        c.connectTimeout = 10_000
        c.readTimeout = 60_000
        c.setRequestProperty("Accept", "application/json")
        if (auth) tokenProvider()?.let {
            c.setRequestProperty("Authorization", "Bearer $it") }
        return c
    }

    private fun readJson(c: HttpURLConnection): Pair<Int, JSONObject> {
        val code = c.responseCode
        val stream = if (code in 200..299) c.inputStream else c.errorStream
        val text = stream?.bufferedReader()?.readText().orEmpty()
        val json = runCatching { JSONObject(text) }.getOrElse { JSONObject() }
        return code to json
    }

    private fun errorOf(code: Int, json: JSONObject, what: String) =
        ApiException(code, json.optString("error",
            "$what failed (HTTP $code)"))

    private fun request(path: String, method: String = "GET",
                        body: JSONObject? = null,
                        auth: Boolean = true): JSONObject {
        val c = conn(path, method, auth)
        if (body != null) {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            c.outputStream.use {
                it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        val (code, json) = readJson(c)
        if (code !in 200..299) throw errorOf(code, json, "Request")
        return json
    }

    override fun pair(code: String, deviceName: String): JSONObject =
        request("/v1/pair", "POST",
            JSONObject().put("code", code.trim())
                .put("client_id", clientId)
                .put("device_name", deviceName),
            auth = false)

    /** Health is authenticated on this server, like everything else. */
    override fun health(): JSONObject = request("/v1/health")

    override fun revoke() { request("/v1/auth/revoke", "POST", JSONObject()) }

    override fun projects(): List<ProjectSummary> =
        request("/v1/projects").optJSONArray("projects").toObjectList()
            .map { ProjectSummary.from(it) }

    override fun createProject(name: String, dimension: String,
                               fps: Double, duration: Double): ProjectDetail =
        ProjectDetail.from(request("/v1/projects", "POST",
            JSONObject().put("name", name).put("dimension", dimension)
                .put("fps", fps).put("duration", duration)))

    override fun project(id: String): ProjectDetail =
        ProjectDetail.from(request(projectPath(id)))

    override fun pull(id: String, sinceRevision: Long): SyncResult {
        val o = request(projectPath(id) + "/sync?since=" + sinceRevision)
        return if (o.optBoolean("up_to_date", false))
            SyncResult.Ok(o.optLong("revision", sinceRevision), null)
        else SyncResult.Ok(o.optLong("revision", sinceRevision),
            o.optJSONObject("manifest"))
    }

    override fun push(id: String, baseRevision: Long, manifest: JSONObject,
                      edits: List<Edit>): SyncResult {
        // Phone edits are server patch ops: the server applies them
        // to its manifest and re-hashes, so the phone never uploads
        // a stale content_hash. A manifest-only push (no edits)
        // PUTs the manifest verbatim.
        val (path, method, body) = if (edits.isNotEmpty()) Triple(
            projectPath(id) + "/patch", "POST",
            JSONObject().put("base_revision", baseRevision)
                .put("ops", JSONArray().apply {
                    edits.forEach { put(it.toJson()) } }))
        else Triple(
            projectPath(id) + "/sync", "PUT",
            JSONObject().put("base_revision", baseRevision)
                .put("manifest", manifest))
        val c = conn(path, method)
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.outputStream.use {
            it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        val (code, json) = readJson(c)
        return when (code) {
            in 200..299 -> SyncResult.Ok(
                json.optLong("revision", baseRevision + 1),
                json.optJSONObject("manifest"))
            409 -> SyncResult.Conflict(
                json.optLong("server_revision", -1),
                json.optJSONObject("server_manifest"),
                json.optString("error", "The workstation copy changed."),
                json.optString("conflict_id"))
            else -> throw errorOf(code, json, "Sync push")
        }
    }

    override fun assets(projectId: String): List<JSONObject> =
        request(projectPath(projectId) + "/assets")
            .optJSONArray("assets").toObjectList()

    override fun uploadAsset(projectId: String, path: String,
                             assetId: String?, kind: String,
                             bytes: ByteArray): JSONObject {
        val sha256 = sha256Hex(bytes)
        var url = projectPath(projectId) + "/assets/" + encPath(path) +
            "?kind=" + enc(kind)
        if (!assetId.isNullOrBlank()) url += "&asset_id=" + enc(assetId)
        val c = conn(url, "PUT")
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/octet-stream")
        c.setRequestProperty("X-Sha256", sha256)
        c.setFixedLengthStreamingMode(bytes.size)
        c.outputStream.use { it.write(bytes) }
        val (code, json) = readJson(c)
        if (code !in 200..299) throw errorOf(code, json, "Asset upload")
        return json
    }

    override fun downloadAsset(projectId: String, path: String,
                               dest: File): String {
        val expected = downloadWithSha(
            projectPath(projectId) + "/assets/" + encPath(path), dest)
        val actual = sha256Hex(dest.readBytes())
        if (expected != null && !actual.equals(expected, ignoreCase = true)) {
            dest.delete()
            throw ApiException(0, "Downloaded asset failed sha256 check")
        }
        return actual
    }

    override fun startRender(projectId: String, kind: String,
                             frameStart: Int, frameEnd: Int): RenderJob =
        RenderJob.from(request(projectPath(projectId) + "/renders", "POST",
            JSONObject().put("kind", kind)
                .put("frame_start", frameStart)
                .put("frame_end", frameEnd)))

    override fun renders(projectId: String): List<RenderJob> =
        request(projectPath(projectId) + "/renders")
            .optJSONArray("renders").toObjectList()
            .map { RenderJob.from(it) }

    /** Server jobs are per-project; aggregate for the Renders tab. */
    override fun renders(): List<RenderJob> = projects().flatMap { p ->
        runCatching {
            request(projectPath(p.id) + "/renders")
                .optJSONArray("renders").toObjectList()
                .map { RenderJob.from(it, p.name) }
        }.getOrDefault(emptyList())
    }.sortedByDescending { it.raw.optDouble("queued_at", 0.0) }

    override fun render(projectId: String, jobId: String): RenderJob =
        RenderJob.from(request(
            projectPath(projectId) + "/renders/" + enc(jobId)))

    override fun cancelRender(projectId: String, jobId: String): RenderJob =
        RenderJob.from(request(projectPath(projectId) + "/renders/" +
            enc(jobId) + "/cancel", "POST", JSONObject()))

    override fun exports(projectId: String): List<ExportItem> =
        exportsOf(projectId, projectId)

    override fun exports(): List<ExportItem> = projects().flatMap { p ->
        runCatching { exportsOf(p.id, p.name) }.getOrDefault(emptyList())
    }

    private fun exportsOf(projectId: String,
                          projectName: String): List<ExportItem> =
        request(projectPath(projectId) + "/exports")
            .optJSONArray("exports").toObjectList().map { o ->
                ExportItem.from(o, projectId, projectName,
                    projectPath(projectId) + "/exports/" +
                        encPath(o.optString("path")))
            }

    /** Export frame sequence = the PNG rows of the exports list. */
    override fun exportFrames(projectId: String): Pair<Double, List<String>> {
        val fps = runCatching { project(projectId).fps() }
            .getOrDefault(24.0)
        val paths = exports(projectId).filter { it.isPng }
            .sortedBy { it.path }.map { it.downloadPath }
        return fps to paths
    }

    override fun previewFrames(projectId: String): Pair<Double, List<String>> {
        val o = request(projectPath(projectId) + "/preview/frames")
        val paths = o.optJSONArray("frames").toObjectList()
            .map { it.optString("download_path") }
            .filter { it.isNotBlank() }
        return o.optDouble("fps", 24.0) to paths
    }

    override fun download(path: String, dest: File) {
        downloadWithSha(path, dest)
    }

    /** Downloads to [dest] via a .part file; returns the server's
     *  X-Sha256 header when present. */
    private fun downloadWithSha(path: String, dest: File): String? {
        val c = conn(path, "GET")
        if (c.responseCode !in 200..299)
            throw ApiException(c.responseCode,
                "Download failed (${c.responseCode})")
        val sha = c.getHeaderField("X-Sha256")
        dest.parentFile?.mkdirs()
        val tmp = File(dest.parentFile, dest.name + ".part")
        c.inputStream.use { input ->
            tmp.outputStream().use { input.copyTo(it) } }
        if (!tmp.renameTo(dest)) {
            tmp.copyTo(dest, overwrite = true); tmp.delete() }
        return sha
    }

    override fun openStream(path: String): InputStream {
        val c = conn(path, "GET")
        if (c.responseCode !in 200..299)
            throw ApiException(c.responseCode,
                "Fetch failed (${c.responseCode})")
        return c.inputStream
    }

    companion object {
        fun sha256Hex(bytes: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(bytes)
                .joinToString("") { "%02x".format(it) }
    }
}
