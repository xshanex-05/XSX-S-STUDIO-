package com.xshanex.xsxstudio.data

import com.xshanex.xsxstudio.net.Edit
import org.json.JSONArray
import org.json.JSONObject

/**
 * Applies lightweight phone edits to a local draft copy of the
 * manifest, mirroring the server's patch semantics exactly
 * (_apply_op in platform/sync/xsx_sync/server.py) so the draft the
 * user sees offline is what the server will produce on Sync.
 * Draft shape stored by CacheStore:
 * {projectId, baseRevision, manifest, edits:[server ops], savedAt}
 * The workstation remains the authority for heavy data (.blend,
 * rigs, simulations); the phone only edits timing/status.
 */
object DraftEditor {

    fun newDraft(projectId: String, baseRevision: Long,
                 manifest: JSONObject): JSONObject =
        JSONObject().put("projectId", projectId)
            .put("baseRevision", baseRevision)
            .put("manifest", JSONObject(manifest.toString()))
            .put("edits", JSONArray())
            .put("savedAt", System.currentTimeMillis())

    fun apply(draft: JSONObject, edit: Edit): JSONObject {
        val manifest = draft.optJSONObject("manifest") ?: JSONObject()
        val project = manifest.optJSONObject("project") ?: manifest
        val f = edit.fields
        when (edit.op) {
            "keyframe.set" -> applyKeyframeSet(project, f)
            "keyframe.delete" -> applyKeyframeDelete(project, f)
            "shot.update" -> applyShotUpdate(project, f)
            "status.set" -> applyStatusSet(project, f)
            "timeline.set" -> applyTimelineSet(project, f)
            "project.rename" -> project.put("name", f.optString("name"))
        }
        val edits = draft.optJSONArray("edits") ?: JSONArray()
            .also { draft.put("edits", it) }
        edits.put(edit.toJson())
        draft.put("savedAt", System.currentTimeMillis())
        return draft
    }

    fun editsOf(draft: JSONObject): List<Edit> {
        val arr = draft.optJSONArray("edits") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            arr.optJSONObject(i)?.let { Edit.fromJson(it) }
        }
    }

    private fun motion(project: JSONObject, name: String): JSONObject? {
        val motions = project.optJSONArray("motions") ?: return null
        return (0 until motions.length()).firstNotNullOfOrNull { i ->
            motions.optJSONObject(i)?.takeIf { it.optString("name") == name }
        }
    }

    /** Server: motions[].tracks[channel] = [{time, value, interp}],
     *  same-time key replaced, sorted by time, duration extended. */
    private fun applyKeyframeSet(project: JSONObject, f: JSONObject) {
        val motion = motion(project, f.optString("motion")) ?: return
        val tracks = motion.optJSONObject("tracks") ?: JSONObject()
            .also { motion.put("tracks", it) }
        val channel = f.optString("channel")
        val time = f.optDouble("time")
        val kept = mutableListOf<JSONObject>()
        val existing = tracks.optJSONArray(channel)
        if (existing != null) for (i in 0 until existing.length()) {
            val key = existing.optJSONObject(i) ?: continue
            if (key.optDouble("time", -1.0) != time) kept.add(key)
        }
        kept.add(JSONObject().put("time", time)
            .put("value", f.opt("value"))
            .put("interp", f.optString("interp", "smooth")))
        kept.sortBy { it.optDouble("time") }
        tracks.put(channel, JSONArray(kept))
        if (time > motion.optDouble("duration", 0.0))
            motion.put("duration", time)
    }

    private fun applyKeyframeDelete(project: JSONObject, f: JSONObject) {
        val motion = motion(project, f.optString("motion")) ?: return
        val tracks = motion.optJSONObject("tracks") ?: return
        val channel = f.optString("channel")
        val existing = tracks.optJSONArray(channel) ?: return
        val kept = (0 until existing.length()).mapNotNull { i ->
            existing.optJSONObject(i)?.takeIf {
                it.optDouble("time", -1.0) != f.optDouble("time", -2.0) }
        }
        // Server refuses to empty a track; keep the local draft sane.
        if (kept.isNotEmpty()) tracks.put(channel, JSONArray(kept))
    }

    private fun applyShotUpdate(project: JSONObject, f: JSONObject) {
        val shots = project.optJSONObject("director")
            ?.optJSONArray("shots") ?: return
        val fields = f.optJSONObject("fields") ?: return
        for (i in 0 until shots.length()) {
            val shot = shots.optJSONObject(i) ?: continue
            if (shot.optString("id") == f.optString("shot_id")) {
                val names = fields.keys()
                while (names.hasNext()) {
                    val name = names.next()
                    shot.put(name, fields.opt(name))
                }
            }
        }
    }

    /** Server: metadata.status, or metadata.shot_status[shot_id]. */
    private fun applyStatusSet(project: JSONObject, f: JSONObject) {
        val metadata = project.optJSONObject("metadata") ?: JSONObject()
            .also { project.put("metadata", it) }
        val shotId = f.optString("shot_id")
        if (shotId.isNotBlank()) {
            val perShot = metadata.optJSONObject("shot_status")
                ?: JSONObject().also { metadata.put("shot_status", it) }
            perShot.put(shotId, f.optString("status"))
        } else metadata.put("status", f.optString("status"))
    }

    private fun applyTimelineSet(project: JSONObject, f: JSONObject) {
        val timeline = project.optJSONObject("timeline") ?: JSONObject()
            .also { project.put("timeline", it) }
        for (field in listOf("fps", "duration")) {
            if (!f.has(field)) continue
            val value = f.optDouble(field)
            project.put(field, value)
            timeline.put(field, value)
            if (field == "duration") {
                val director = project.optJSONObject("director")
                    ?: JSONObject().also { project.put("director", it) }
                director.put("duration", value)
            }
        }
    }

    /** Flatten keyframes (motions[].tracks) for the timeline screen. */
    data class KeyRow(val motion: String, val channel: String,
                      val index: Int, val time: Double, val value: Double)

    fun keyframes(project: JSONObject): List<KeyRow> {
        val out = mutableListOf<KeyRow>()
        val motions = project.optJSONArray("motions") ?: return out
        for (i in 0 until motions.length()) {
            val motion = motions.optJSONObject(i) ?: continue
            val name = motion.optString("name", "motion $i")
            val tracks = motion.optJSONObject("tracks") ?: continue
            val channels = tracks.keys()
            while (channels.hasNext()) {
                val channel = channels.next()
                val keys = tracks.optJSONArray(channel) ?: continue
                for (k in 0 until keys.length()) {
                    val key = keys.optJSONObject(k) ?: continue
                    out.add(KeyRow(name, channel, k,
                        key.optDouble("time"), key.optDouble("value")))
                }
            }
        }
        return out.sortedWith(
            compareBy({ it.motion }, { it.channel }, { it.time }))
    }
}
