package com.xshanex.xsxstudio.net

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Wire models for the actual sync-server contract
 *  (platform/sync/xsx_sync/server.py; table in
 *  platform/android/README.md). Field names below are the server's
 *  snake_case names, parsed exactly; unknown fields stay in [raw]
 *  so a newer server never breaks this client. */

/** Server epoch-seconds float (updated_at / queued_at / …) -> text. */
internal fun epochText(o: JSONObject, key: String): String {
    val seconds = o.optDouble(key, 0.0)
    if (seconds <= 0.0) return ""
    return SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US)
        .format(Date((seconds * 1000).toLong()))
}

/** One row of GET /v1/projects:
 *  {id, name, dimension, revision, vector, updated_at, content_hash, status} */
data class ProjectSummary(
    val id: String, val name: String, val dimension: String,
    val revision: Long, val updatedAt: String, val status: String,
    val contentHash: String,
    val raw: JSONObject,
) {
    companion object {
        fun from(o: JSONObject) = ProjectSummary(
            id = o.optString("id"),
            name = o.optString("name", o.optString("id", "Untitled")),
            dimension = o.optString("dimension", "3d"),
            revision = o.optLong("revision", 0),
            updatedAt = epochText(o, "updated_at"),
            status = o.optString("status", "draft"),
            contentHash = o.optString("content_hash"),
            raw = o,
        )
    }
}

/** GET /v1/projects/{id} (also create/push/patch/pull responses):
 *  {id, revision, vector, updated_at, updated_by, manifest} */
data class ProjectDetail(
    val summary: ProjectSummary,
    /** The xsx-project manifest: {format, version, content_hash, project:{...}} */
    val manifest: JSONObject,
) {
    val project: JSONObject get() = manifest.optJSONObject("project") ?: manifest
    fun list(key: String): JSONArray = project.optJSONArray(key) ?: JSONArray()
    fun shots(): JSONArray = project.optJSONObject("director")
        ?.optJSONArray("shots") ?: JSONArray()
    /** Per-shot status lives in metadata.shot_status (server status.set). */
    fun shotStatus(shotId: String): String =
        project.optJSONObject("metadata")?.optJSONObject("shot_status")
            ?.optString(shotId, "")?.takeIf { it.isNotBlank() }
            ?: project.optJSONObject("metadata")?.optString("status", "draft")
            ?: "draft"
    fun fps(): Double = project.optDouble("fps", 24.0)
    fun duration(): Double = project.optDouble("duration", 0.0)

    companion object {
        fun from(o: JSONObject): ProjectDetail {
            val manifest = o.optJSONObject("manifest") ?: JSONObject()
            val project = manifest.optJSONObject("project") ?: JSONObject()
            val summary = ProjectSummary.from(JSONObject()
                .put("id", o.optString("id"))
                .put("name", project.optString("name", o.optString("id")))
                .put("dimension", project.optString("dimension", "3d"))
                .put("revision", o.optLong("revision", 0))
                .put("updated_at", o.optDouble("updated_at", 0.0))
                .put("content_hash", manifest.optString("content_hash"))
                .put("status", project.optJSONObject("metadata")
                    ?.optString("status", "draft") ?: "draft"))
            return ProjectDetail(summary, manifest)
        }
    }
}

/** One render job: {id, project_id, kind, frame_start, frame_end,
 *  scene, blend_path, status, queued_at, queued_by, started_at,
 *  finished_at, detail}. The server reports no progress percentage;
 *  status is queued/running/cancelling/done/failed/cancelled/
 *  interrupted. [projectName] is filled in by the aggregating
 *  client (jobs are per-project on the server). */
data class RenderJob(
    val id: String, val projectId: String, val projectName: String,
    val status: String, val kind: String,
    val frameStart: Int, val frameEnd: Int,
    val queuedAt: String, val message: String,
    val raw: JSONObject,
) {
    val isActive get() = status in setOf("queued", "running", "cancelling")
    companion object {
        fun from(o: JSONObject, projectName: String = ""): RenderJob {
            val detail = o.optJSONObject("detail")
            return RenderJob(
                id = o.optString("id"),
                projectId = o.optString("project_id"),
                projectName = projectName.ifBlank { o.optString("project_id") },
                status = o.optString("status", "queued").lowercase(),
                kind = o.optString("kind", "preview"),
                frameStart = o.optInt("frame_start", 1),
                frameEnd = o.optInt("frame_end", 1),
                queuedAt = epochText(o, "queued_at"),
                message = detail?.optString("error", "")
                    ?.takeIf { it.isNotBlank() }
                    ?: detail?.optString("note", "") ?: "",
                raw = o,
            )
        }
    }
}

/** One row of GET /v1/projects/{id}/exports: {path, size, sha256}.
 *  Exports are per-project on the server; the client aggregates. */
data class ExportItem(
    val projectId: String, val projectName: String, val path: String,
    val name: String, val kind: String, val sizeBytes: Long,
    val sha256: String, val downloadPath: String,
    val raw: JSONObject,
) {
    /** Unique row key across projects. */
    val id: String get() = "$projectId/$path"
    val isPng: Boolean get() = name.lowercase().endsWith(".png")
    companion object {
        fun from(o: JSONObject, projectId: String, projectName: String,
                 downloadPath: String): ExportItem {
            val path = o.optString("path")
            val name = path.substringAfterLast('/')
            return ExportItem(
                projectId = projectId, projectName = projectName,
                path = path, name = name,
                kind = name.substringAfterLast('.', "file").lowercase(),
                sizeBytes = o.optLong("size", 0),
                sha256 = o.optString("sha256"),
                downloadPath = downloadPath, raw = o,
            )
        }
    }
}

/** One preview/export frame: where to fetch it and the sha256 the
 *  downloaded bytes must match ("" when the server did not say).
 *  The sha keys the on-disk cache, so a re-rendered frame with the
 *  same name is never replayed stale. */
data class FrameRef(val path: String, val sha256: String = "")

/** One lightweight phone edit = one server patch op, verbatim:
 *  POST /v1/projects/{id}/patch {base_revision, ops:[op, ...]}.
 *  Op names/fields are the server's (see _apply_op in server.py):
 *  keyframe.set/delete, shot.update, status.set, timeline.set,
 *  project.rename. There is no note op on the server.
 *
 *  shot.add / shot.delete are phone-local draft ops: the server has
 *  no such patch op, so a draft containing one syncs by PUTting the
 *  whole edited manifest (content_hash stripped; the server
 *  recomputes it) under the same base-revision conflict rule.
 *  They are never sent to /patch. */
data class Edit(val op: String, val fields: JSONObject) {
    val isLocalOnly: Boolean get() = op in LOCAL_ONLY_OPS
    fun toJson(): JSONObject = JSONObject(fields.toString()).put("op", op)
    companion object {
        /** Server statuses for status.set (project or per-shot). */
        val STATUSES = listOf("draft", "in_progress", "review",
            "approved", "final", "blocked", "archived")

        fun keyframeSet(motion: String, channel: String,
                        time: Double, value: Double,
                        interp: String = "smooth") = Edit("keyframe.set",
            JSONObject().put("motion", motion).put("channel", channel)
                .put("time", time).put("value", value).put("interp", interp))
        fun keyframeDelete(motion: String, channel: String,
                           time: Double) = Edit("keyframe.delete",
            JSONObject().put("motion", motion).put("channel", channel)
                .put("time", time))
        fun shotUpdate(shotId: String, fields: JSONObject) =
            Edit("shot.update", JSONObject().put("shot_id", shotId)
                .put("fields", fields))
        fun statusSet(status: String, shotId: String? = null): Edit {
            val f = JSONObject().put("status", status)
            if (shotId != null) f.put("shot_id", shotId)
            return Edit("status.set", f)
        }
        fun timelineSet(fps: Double? = null, duration: Double? = null): Edit {
            val f = JSONObject()
            if (fps != null) f.put("fps", fps)
            if (duration != null) f.put("duration", duration)
            return Edit("timeline.set", f)
        }
        fun projectRename(name: String) = Edit("project.rename",
            JSONObject().put("name", name))

        /** Phone-local: append a shot to director.shots in the draft. */
        fun shotAdd(shot: JSONObject) = Edit("shot.add",
            JSONObject().put("shot", JSONObject(shot.toString())))
        /** Phone-local: remove a shot (and its status) from the draft. */
        fun shotDelete(shotId: String) = Edit("shot.delete",
            JSONObject().put("shot_id", shotId))

        val LOCAL_ONLY_OPS = setOf("shot.add", "shot.delete")
        /** Every op a stored draft may legitimately contain. */
        val KNOWN_OPS = setOf("keyframe.set", "keyframe.delete",
            "shot.update", "status.set", "timeline.set",
            "project.rename") + LOCAL_ONLY_OPS

        /** Parse one stored op; migrates pre-alignment drafts
         *  ({type, payload} with shot.status / keyframe.set) and
         *  drops note.add, which the server never accepted. */
        fun fromJson(o: JSONObject): Edit? {
            val op = o.optString("op")
            if (op.isNotBlank()) {
                // Unknown op (newer app / corrupt draft): never replay
                // it at the server patch endpoint.
                if (op !in KNOWN_OPS) return null
                val fields = JSONObject(o.toString()).apply { remove("op") }
                return Edit(op, fields)
            }
            val payload = o.optJSONObject("payload") ?: return null
            return when (o.optString("type")) {
                "keyframe.set" -> keyframeSet(
                    payload.optString("motion"), payload.optString("channel"),
                    payload.optDouble("time"), payload.optDouble("value"))
                "shot.status" -> payload.optString("status")
                    .takeIf { it in STATUSES }
                    ?.let { statusSet(it, payload.optString("shotId")) }
                else -> null // note.add etc.: no server op, cannot sync
            }
        }
    }
}

sealed class SyncResult {
    data class Ok(val revision: Long, val manifest: JSONObject?) : SyncResult()
    /** HTTP 409 {error, conflict_id, server_revision, server_manifest,
     *  client_manifest, vector}: server moved since our base. UI must ask. */
    data class Conflict(val serverRevision: Long, val serverManifest: JSONObject?,
                        val message: String, val conflictId: String = "")
        : SyncResult()
}

class ApiException(val status: Int, message: String) : Exception(message)
