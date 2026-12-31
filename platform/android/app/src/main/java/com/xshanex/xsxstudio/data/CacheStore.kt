package com.xshanex.xsxstudio.data

import android.content.Context
import org.json.JSONObject
import java.io.File

/**
 * Offline cache + unsaved-draft preservation.
 *
 * cache/  — last good server JSON (projects, manifest, renders, exports)
 * drafts/ — local edits not yet accepted by the server. A draft is
 *           written on every edit, survives process death / reboot,
 *           and is only cleared after a successful sync push or an
 *           explicit "discard / take server" choice in conflict UI.
 */
class CacheStore(context: Context) {
    private val cacheDir = File(context.filesDir, "cache").apply { mkdirs() }
    private val draftDir = File(context.filesDir, "drafts").apply { mkdirs() }
    val framesDir = File(context.cacheDir, "frames").apply { mkdirs() }

    private fun safe(name: String) = name.replace(Regex("[^A-Za-z0-9._-]"), "_")

    fun putCache(key: String, json: String) =
        File(cacheDir, safe(key) + ".json").writeText(json)

    fun getCache(key: String): String? =
        File(cacheDir, safe(key) + ".json").takeIf { it.exists() }?.readText()

    fun saveDraft(projectId: String, draft: JSONObject) =
        File(draftDir, safe(projectId) + ".json").writeText(draft.toString())

    fun draft(projectId: String): JSONObject? =
        File(draftDir, safe(projectId) + ".json").takeIf { it.exists() }
            ?.let { runCatching { JSONObject(it.readText()) }.getOrNull() }

    fun hasDraft(projectId: String): Boolean =
        File(draftDir, safe(projectId) + ".json").exists()

    fun clearDraft(projectId: String) {
        File(draftDir, safe(projectId) + ".json").delete()
    }

    fun draftProjectIds(): List<String> =
        draftDir.listFiles()?.map { it.nameWithoutExtension } ?: emptyList()
}
