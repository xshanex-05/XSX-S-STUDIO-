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

    /** Write via temp file + rename so process death mid-write can
     *  never leave a truncated cache/draft behind. */
    private fun writeAtomic(dest: File, text: String) {
        val tmp = File(dest.parentFile, dest.name + ".tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(dest)) {
            tmp.copyTo(dest, overwrite = true); tmp.delete()
        }
    }

    fun putCache(key: String, json: String) =
        writeAtomic(File(cacheDir, safe(key) + ".json"), json)

    fun getCache(key: String): String? =
        File(cacheDir, safe(key) + ".json").takeIf { it.exists() }?.readText()

    fun saveDraft(projectId: String, draft: JSONObject) =
        writeAtomic(File(draftDir, safe(projectId) + ".json"),
            draft.toString())

    fun draft(projectId: String): JSONObject? =
        File(draftDir, safe(projectId) + ".json").takeIf { it.exists() }
            ?.let { runCatching { JSONObject(it.readText()) }.getOrNull() }

    fun hasDraft(projectId: String): Boolean =
        File(draftDir, safe(projectId) + ".json").exists()

    fun clearDraft(projectId: String) {
        File(draftDir, safe(projectId) + ".json").delete()
    }

    fun draftProjectIds(): List<String> =
        draftDir.listFiles()
            ?.filter { it.name.endsWith(".json") }
            ?.map { it.nameWithoutExtension } ?: emptyList()
}
