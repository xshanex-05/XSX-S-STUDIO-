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
 * {projectId, baseRevision, manifest, edits:[ops], savedAt}
 * Most ops are server patch ops. shot.add / shot.delete are
 * phone-local (no server patch op): they are applied here and the
 * draft syncs by manifest PUT under the same conflict rule.
 * The workstation remains the authority for heavy data (.blend,
 * rigs, simulations); the phone only edits timing/status/shots.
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
            "shot.add" -> applyShotAdd(project, f)
            "shot.delete" -> applyShotDelete(project, f)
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

    /** Phone-local shot.add: append, keep shots sorted by start.
     *  Duplicate ids are ignored (UI validates first). */
    private fun applyShotAdd(project: JSONObject, f: JSONObject) {
        val shot = f.optJSONObject("shot") ?: return
        val id = shot.optString("id")
        if (id.isBlank()) return
        val director = project.optJSONObject("director") ?: JSONObject()
            .also { project.put("director", it) }
        val existing = director.optJSONArray("shots") ?: JSONArray()
        val kept = (0 until existing.length())
            .mapNotNull { existing.optJSONObject(it) }
        if (kept.any { it.optString("id") == id }) return
        val all = (kept + JSONObject(shot.toString()))
            .sortedBy { it.optDouble("start", 0.0) }
        director.put("shots", JSONArray(all))
    }

    /** Phone-local shot.delete: drop the shot and its status. */
    private fun applyShotDelete(project: JSONObject, f: JSONObject) {
        val id = f.optString("shot_id")
        val director = project.optJSONObject("director") ?: return
        val existing = director.optJSONArray("shots") ?: return
        val kept = (0 until existing.length())
            .mapNotNull { existing.optJSONObject(it) }
            .filter { it.optString("id") != id }
        director.put("shots", JSONArray(kept))
        project.optJSONObject("metadata")
            ?.optJSONObject("shot_status")?.remove(id)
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

    /** Motion names available for adding a keyframe (the phone
     *  cannot create a motion; that is workstation authoring). */
    fun motionNames(project: JSONObject): List<String> {
        val motions = project.optJSONArray("motions") ?: return emptyList()
        return (0 until motions.length()).mapNotNull { i ->
            motions.optJSONObject(i)?.optString("name")
                ?.takeIf { it.isNotBlank() }
        }
    }

    /** Existing channels of one motion (a new channel name may
     *  also be typed; keyframe.set creates the track). */
    fun channels(project: JSONObject, motionName: String): List<String> {
        val tracks = motion(project, motionName)
            ?.optJSONObject("tracks") ?: return emptyList()
        val out = mutableListOf<String>()
        val keys = tracks.keys()
        while (keys.hasNext()) out.add(keys.next())
        return out.sorted()
    }

    /** Keys in one track; the server refuses to empty a track, so
     *  the UI blocks deleting the last key. */
    fun trackKeyCount(project: JSONObject, motionName: String,
                      channel: String): Int =
        motion(project, motionName)?.optJSONObject("tracks")
            ?.optJSONArray(channel)?.length() ?: 0

    fun shots(project: JSONObject): List<JSONObject> {
        val arr = project.optJSONObject("director")
            ?.optJSONArray("shots") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
    }
}
