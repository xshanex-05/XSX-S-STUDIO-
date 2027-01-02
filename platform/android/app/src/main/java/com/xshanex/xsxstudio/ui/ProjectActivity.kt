package com.xshanex.xsxstudio.ui

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import android.text.InputType
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.data.DraftEditor
import com.xshanex.xsxstudio.net.ApiException
import com.xshanex.xsxstudio.net.Edit
import com.xshanex.xsxstudio.net.HttpXsxApi
import com.xshanex.xsxstudio.net.ProjectDetail
import com.xshanex.xsxstudio.net.SyncResult
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class ProjectActivity : AppCompatActivity() {
    private lateinit var projectId: String
    private lateinit var adapter: RowAdapter
    private lateinit var meta: TextView
    private lateinit var syncStatus: TextView
    private var detail: ProjectDetail? = null
    private var tab = "Overview"

    private val importPicker = registerForActivityResult(
        ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        if (uris.isNotEmpty()) importUris(uris)
    }

    private var pendingAsset: Pair<String, String>? = null // path to sha256
    private val saveAsset = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")) { uri: Uri? ->
        val (path, sha) = pendingAsset ?: return@registerForActivityResult
        if (uri == null) return@registerForActivityResult
        val api = app.api() ?: run {
            toast("Not connected — downloads need the workstation.")
            return@registerForActivityResult
        }
        syncStatus.text = "Downloading $path…"
        io({
            val tmp = File(cacheDir, "asset-download")
            api.downloadAsset(projectId, path, tmp)
            if (sha.isNotBlank() &&
                !HttpXsxApi.sha256Hex(tmp)
                    .equals(sha, ignoreCase = true)) {
                tmp.delete()
                throw IllegalStateException(
                    "Asset failed sha256 check; discarded")
            }
            contentResolver.openOutputStream(uri)?.use { out ->
                tmp.inputStream().use { it.copyTo(out) }
            } ?: throw IllegalStateException("Could not open destination")
            tmp.delete()
        }, onOk = { syncStatus.text = "Saved $path" },
            onErr = { syncStatus.text = "Download failed: ${it.message}" })
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_project)
        projectId = intent.getStringExtra(EXTRA_ID) ?: run { finish(); return }
        findViewById<TextView>(R.id.projectTitle).text =
            intent.getStringExtra(EXTRA_NAME) ?: projectId
        meta = findViewById(R.id.projectMeta)
        syncStatus = findViewById(R.id.syncStatus)
        val list = findViewById<RecyclerView>(R.id.list)
        list.layoutManager = LinearLayoutManager(this)
        adapter = RowAdapter(emptyList()) { row -> onRow(row) }
        list.adapter = adapter

        val actions = findViewById<LinearLayout>(R.id.actionRow)
        chipButton(actions, "▶ Preview", filled = true) {
            startActivity(Intent(this, PreviewActivity::class.java)
                .putExtra(PreviewActivity.EXTRA_PROJECT_ID, projectId)
                .putExtra(PreviewActivity.EXTRA_TITLE,
                    intent.getStringExtra(EXTRA_NAME) ?: projectId))
        }
        chipButton(actions, "Timeline") {
            startActivity(Intent(this, TimelineActivity::class.java)
                .putExtra(EXTRA_ID, projectId)
                .putExtra(EXTRA_NAME, intent.getStringExtra(EXTRA_NAME)))
        }
        chipButton(actions, "Storyboard") {
            startActivity(Intent(this, StoryboardActivity::class.java)
                .putExtra(EXTRA_ID, projectId)
                .putExtra(EXTRA_NAME, intent.getStringExtra(EXTRA_NAME)))
        }
        chipButton(actions, "Import media") {
            importPicker.launch(arrayOf("image/*", "audio/*", "video/*"))
        }
        chipButton(actions, "Render") { chooseRenderPreset() }
        chipButton(actions, "Sync") { syncNow() }

        val tabs = findViewById<LinearLayout>(R.id.tabRow)
        listOf("Overview", "Scenes", "Characters", "Assets", "Shots").forEach { name ->
            chipButton(tabs, name) { tab = name; showTab() }
        }
        load()
    }

    override fun onResume() { super.onResume(); updateSyncLine() }

    private fun showCached(note: String): Boolean {
        val cached = app.cache.getCache("project-$projectId") ?: return false
        val o = runCatching { JSONObject(cached) }.getOrNull() ?: return false
        val manifest = o.optJSONObject("manifest") ?: JSONObject()
        detail = ProjectDetail.from(JSONObject()
            .put("id", projectId)
            .put("revision", o.optLong("revision", 0))
            .put("manifest", manifest))
        meta.text = note
        showTab(); updateSyncLine()
        return true
    }

    private fun load() {
        val api = app.api() ?: run {
            if (!showCached(getString(R.string.offline)))
                meta.text = "Not connected and no cached copy of " +
                    "this project on the phone yet."
            updateSyncLine()
            return
        }
        meta.text = "Loading from workstation…"
        io({ api.project(projectId) },
            onOk = { d ->
                detail = d
                app.cache.putCache("project-$projectId",
                    JSONObject().put("revision", d.summary.revision)
                        .put("manifest", d.manifest).toString())
                showTab(); updateSyncLine()
            },
            onErr = { err ->
                val note = if (err is ApiException && err.status == 401)
                    "Pairing expired or revoked — cached copy shown. " +
                        "Pair again to sync."
                else getString(R.string.offline)
                if (!showCached(note))
                    meta.text = "Could not load: ${err.message}"
                updateSyncLine()
            })
    }

    private fun effectiveManifest(): JSONObject? {
        val draft = app.cache.draft(projectId)
        if (draft != null) return draft.optJSONObject("manifest")
        return detail?.manifest
    }

    private fun updateSyncLine() {
        val draft = app.cache.draft(projectId)
        syncStatus.text = when {
            draft == null -> "Synced · revision ${detail?.summary?.revision ?: "?"}"
            else -> {
                val n = DraftEditor.editsOf(draft).size
                "● Unsaved draft on this phone ($n edit(s), base rev " +
                    "${draft.optLong("baseRevision")}) — tap Sync"
            }
        }
    }

    private fun showTab() {
        val manifest = effectiveManifest() ?: return
        val project = manifest.optJSONObject("project") ?: manifest
        val fps = project.optDouble("fps", 24.0)
        val duration = project.optDouble("duration", 0.0)
        meta.text = "${project.optString("dimension", "3d").uppercase()} · " +
            "${project.optString("backend", "blender")} · $fps fps · ${duration}s" +
            if (project.optString("idea").isNotBlank())
                "\n${project.optString("idea")}" else ""
        fun rowsOf(arr: JSONArray?, titleKeys: List<String>,
                   sub: (JSONObject) -> String, badge: (JSONObject) -> String,
                   key: (JSONObject) -> String = { o ->
                       titleKeys.firstNotNullOfOrNull {
                           o.optString(it).takeIf { s -> s.isNotBlank() }
                       } ?: "" }): List<Row> {
            if (arr == null) return emptyList()
            return (0 until arr.length()).mapNotNull { i ->
                val o = arr.optJSONObject(i) ?: return@mapNotNull null
                val title = titleKeys.firstNotNullOfOrNull {
                    o.optString(it).takeIf { s -> s.isNotBlank() } } ?: "Item ${i + 1}"
                Row(title, sub(o), badge(o), key(o).ifBlank { title })
            }
        }
        val rows = when (tab) {
            "Scenes" -> rowsOf(project.optJSONArray("scenes"), listOf("name", "id"),
                { o -> "${o.optJSONArray("graph")?.length() ?: o.optJSONArray("nodes")?.length() ?: 0} node(s)" },
                { "SCENE" })
            "Characters" -> rowsOf(project.optJSONArray("characters"), listOf("name", "id"),
                { o -> listOf(o.optString("role"), o.optJSONObject("rig")?.optString("name") ?: "")
                    .filter { it.isNotBlank() }.joinToString(" · ") },
                { "CHARACTER" })
            "Assets" -> rowsOf(project.optJSONArray("assets"), listOf("id", "path"),
                { o -> listOf(o.optString("kind"), o.optString("path"),
                    o.optString("sha256").take(12).let { if (it.isBlank()) "" else "sha256 $it…" },
                    "tap to download")
                    .filter { it.isNotBlank() }.joinToString(" · ") },
                { o -> o.optString("kind", "asset").uppercase() },
                key = { o -> "asset:" + o.optString("path") + "|" +
                    o.optString("sha256") })
            "Shots" -> rowsOf(project.optJSONObject("director")?.optJSONArray("shots"),
                listOf("id", "name"),
                { o -> "scene ${o.optString("scene_id", o.optString("sceneId"))} · " +
                    "${o.optDouble("start", o.optDouble("start_time", 0.0))}s–" +
                    "${o.optDouble("end", o.optDouble("end_time", 0.0))}s" },
                { o -> (project.optJSONObject("metadata")
                    ?.optJSONObject("shot_status")
                    ?.optString(o.optString("id"), "")?.takeIf { it.isNotBlank() }
                    ?: project.optJSONObject("metadata")
                        ?.optString("status", "draft") ?: "draft").uppercase() })
            else -> listOf(
                Row("Rename project",
                    project.optString("name", projectId) +
                        " · saved as an offline draft, syncs later",
                    "EDIT", "__rename__"),
                Row("Project status",
                    (project.optJSONObject("metadata")
                        ?.optString("status", "draft") ?: "draft") +
                        " · tap to change (draft)",
                    "EDIT", "__status__"),
                Row("Timeline settings",
                    "$fps fps · ${duration}s · tap to edit fps/duration (draft)",
                    "EDIT", "__timeline_settings__"),
                Row("Scenes", "${project.optJSONArray("scenes")?.length() ?: 0} scene(s)", "", "Scenes"),
                Row("Characters", "${project.optJSONArray("characters")?.length() ?: 0} character(s)", "", "Characters"),
                Row("Assets", "${project.optJSONArray("assets")?.length() ?: 0} asset(s)", "", "Assets"),
                Row("Shots", "${project.optJSONObject("director")?.optJSONArray("shots")?.length() ?: 0} shot(s)", "", "Shots"),
                Row("Motions / timeline", "${project.optJSONArray("motions")?.length() ?: 0} motion(s) · tap Timeline to tweak keys", "", "Timeline"),
                Row("Manifest", "format ${manifest.optString("format", "xsx-project")} v${manifest.optInt("version", 1)} · hash ${manifest.optString("content_hash").take(12)}…", "", "Manifest"),
            )
        }
        adapter.submit(rows.ifEmpty {
            listOf(Row("Nothing here yet", "This section is empty in the project manifest.", ""))
        })
    }

    /** Draft from cache/draft store, creating one from the cached
     *  manifest when needed. Null (with toast) when never loaded. */
    private fun ensureDraft(): JSONObject? {
        app.cache.draft(projectId)?.let { return it }
        val cached = app.cache.getCache("project-$projectId") ?: run {
            toast("Open the project once while connected first.")
            return null
        }
        val o = JSONObject(cached)
        val draft = DraftEditor.newDraft(projectId,
            o.optLong("revision", 0),
            o.optJSONObject("manifest") ?: JSONObject())
        app.cache.saveDraft(projectId, draft)
        return draft
    }

    private fun applyDraftEdit(edit: Edit) {
        val draft = ensureDraft() ?: return
        DraftEditor.apply(draft, edit)
        app.cache.saveDraft(projectId, draft)
        toast("Saved to draft — sync when ready")
        showTab(); updateSyncLine()
    }

    private fun editRename() {
        val project = effectiveManifest()
            ?.optJSONObject("project") ?: JSONObject()
        val input = EditText(this).apply {
            setText(project.optString("name")); hint = "Project name"
        }
        AlertDialog.Builder(this).setTitle("Rename project")
            .setView(input)
            .setPositiveButton("Save draft") { _, _ ->
                val name = input.text.toString().trim()
                if (name.isBlank()) { toast("Name cannot be empty."); return@setPositiveButton }
                applyDraftEdit(Edit.projectRename(name))
                findViewById<TextView>(R.id.projectTitle).text = name
            }.setNegativeButton("Cancel", null).show()
    }

    private fun editProjectStatus() {
        val statuses = Edit.STATUSES.toTypedArray()
        AlertDialog.Builder(this).setTitle("Project status")
            .setItems(statuses) { _, which ->
                applyDraftEdit(Edit.statusSet(statuses[which]))
            }.show()
    }

    private fun editTimelineSettings() {
        val project = effectiveManifest()
            ?.optJSONObject("project") ?: JSONObject()
        val number = InputType.TYPE_CLASS_NUMBER or
            InputType.TYPE_NUMBER_FLAG_DECIMAL
        val fpsInput = EditText(this).apply {
            hint = "FPS"; inputType = number
            setText(project.optDouble("fps", 24.0).toString())
        }
        val durationInput = EditText(this).apply {
            hint = "Duration (seconds)"; inputType = number
            setText(project.optDouble("duration", 0.0).toString())
        }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 24, 48, 0)
            addView(fpsInput); addView(durationInput)
        }
        AlertDialog.Builder(this).setTitle("Timeline settings")
            .setView(box)
            .setPositiveButton("Save draft") { _, _ ->
                val fps = fpsInput.text.toString().toDoubleOrNull()
                val duration = durationInput.text.toString().toDoubleOrNull()
                if (fps == null || fps <= 0 || fps > 240 ||
                    duration == null || duration <= 0 || duration > 3600) {
                    toast("Enter fps (0–240) and duration (0–3600s).")
                    return@setPositiveButton
                }
                applyDraftEdit(Edit.timelineSet(fps, duration))
            }.setNegativeButton("Cancel", null).show()
    }

    private fun onRow(row: Row) {
        when {
            row.key == "__rename__" -> editRename()
            row.key == "__status__" -> editProjectStatus()
            row.key == "__timeline_settings__" -> editTimelineSettings()
            row.key.startsWith("asset:") -> {
                val spec = row.key.removePrefix("asset:")
                val path = spec.substringBefore('|')
                val sha = spec.substringAfter('|', "")
                if (path.isBlank()) { toast("Asset has no path."); return }
                pendingAsset = path to sha
                saveAsset.launch(path.substringAfterLast('/'))
            }
            row.key in listOf("Scenes", "Characters", "Assets", "Shots") -> {
                tab = row.key; showTab()
            }
            row.key == "Timeline" -> startActivity(Intent(this, TimelineActivity::class.java)
                .putExtra(EXTRA_ID, projectId)
                .putExtra(EXTRA_NAME, intent.getStringExtra(EXTRA_NAME)))
            row.key == "Manifest" -> effectiveManifest()?.let { m ->
                AlertDialog.Builder(this).setTitle("Project manifest")
                    .setMessage(m.toString(2).take(6000))
                    .setPositiveButton("Close", null).show()
            }
            else -> toast(row.title)
        }
    }

    private fun chooseRenderPreset() {
        val kinds = arrayOf("preview", "final")
        // Server job: {kind, frame_start, frame_end}; default is the
        // whole project duration at manifest fps, range editable.
        val fps = detail?.fps() ?: 24.0
        val frames = kotlin.math.max(1,
            kotlin.math.ceil((detail?.duration() ?: 0.0) * fps).toInt())
        AlertDialog.Builder(this).setTitle("Start render on workstation")
            .setMessage("Rendering runs on the Windows workstation, " +
                "not this phone. The server reports status, not a " +
                "progress percentage." +
                if (app.cache.hasDraft(projectId))
                    "\n\nYou have an unsynced draft: sync first or the " +
                        "render uses the workstation copy." else "")
            .setItems(arrayOf("Preview render (fast)",
                "Final render")) { _, which ->
                val startInput = EditText(this).apply {
                    hint = "First frame"; setText("1")
                    inputType = InputType.TYPE_CLASS_NUMBER
                }
                val endInput = EditText(this).apply {
                    hint = "Last frame"; setText(frames.toString())
                    inputType = InputType.TYPE_CLASS_NUMBER
                }
                val box = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(48, 24, 48, 0)
                    addView(startInput); addView(endInput)
                }
                AlertDialog.Builder(this)
                    .setTitle("${kinds[which]} render frame range")
                    .setView(box)
                    .setPositiveButton("Start render") { _, _ ->
                        val start = startInput.text.toString().toIntOrNull()
                        val end = endInput.text.toString().toIntOrNull()
                        if (start == null || end == null ||
                            start < 1 || end < start) {
                            toast("Enter frames with 1 ≤ start ≤ end.")
                            return@setPositiveButton
                        }
                        val api = app.api() ?: run {
                            toast("Not connected — renders run on " +
                                "the workstation.")
                            return@setPositiveButton
                        }
                        syncStatus.text = "Starting ${kinds[which]} render…"
                        io({ api.startRender(projectId, kinds[which],
                                start, end) },
                            onOk = { job ->
                                toast("Render ${job.status}: ${job.id}")
                                syncStatus.text =
                                    "Render ${job.status} · frames " +
                                        "$start–$end · see Renders tab"
                            },
                            onErr = { syncStatus.text =
                                "Render start failed: ${it.message}" })
                    }.setNegativeButton("Cancel", null).show()
            }.show()
    }

    /** Push draft if present, otherwise pull latest. 409 -> conflict UI. */
    private fun syncNow(forceBaseRevision: Long? = null) {
        val api = app.api() ?: run {
            syncStatus.text = "Not connected (or pairing expired) — " +
                "draft kept on this phone. Pair again, then Sync."
            return
        }
        val draft = app.cache.draft(projectId)
        if (draft == null) {
            syncStatus.text = "Pulling latest…"
            io({ api.pull(projectId, detail?.summary?.revision ?: 0) },
                onOk = { result ->
                    if (result is SyncResult.Ok && result.manifest != null) load()
                    else { syncStatus.text = "Already up to date"; load() }
                },
                onErr = { syncStatus.text = "Pull failed (offline?): ${it.message}" })
            return
        }
        val base = forceBaseRevision ?: draft.optLong("baseRevision", 0)
        val manifest = draft.optJSONObject("manifest") ?: JSONObject()
        val edits = DraftEditor.editsOf(draft)
        syncStatus.text = "Pushing ${edits.size} edit(s)…"
        io({ api.push(projectId, base, manifest, edits) },
            onOk = { result ->
                when (result) {
                    is SyncResult.Ok -> {
                        app.cache.clearDraft(projectId)
                        toast("Synced · revision ${result.revision}")
                        load()
                    }
                    is SyncResult.Conflict -> showConflict(result, draft)
                }
            },
            onErr = { err ->
                syncStatus.text = if (err is ApiException &&
                        err.status == 401)
                    "Pairing expired or revoked — draft kept. " +
                        "Pair again, then Sync."
                else "Push failed, draft kept: ${err.message}"
            })
    }

    /** Side-by-side counts so Keep mine / Take workstation is an
     *  informed choice, not a blind overwrite. */
    private fun conflictSummary(serverManifest: JSONObject?,
                                draft: JSONObject): String {
        fun describe(manifest: JSONObject?): String {
            val project = manifest?.optJSONObject("project")
                ?: return "unavailable"
            val shots = project.optJSONObject("director")
                ?.optJSONArray("shots")?.length() ?: 0
            return "\"${project.optString("name", "?")}\" · " +
                "${project.optDouble("fps", 0.0)} fps · " +
                "${project.optDouble("duration", 0.0)}s · " +
                "$shots shot(s) · " +
                "${project.optJSONArray("assets")?.length() ?: 0} asset(s) · " +
                "${project.optJSONArray("motions")?.length() ?: 0} motion(s) · " +
                "status ${project.optJSONObject("metadata")
                    ?.optString("status", "draft") ?: "draft"}"
        }
        val ops = DraftEditor.editsOf(draft)
            .groupingBy { it.op }.eachCount().entries
            .sortedBy { it.key }
            .joinToString(", ") { "${it.key} ×${it.value}" }
            .ifBlank { "none recorded" }
        return "Workstation: ${describe(serverManifest)}\n" +
            "This phone: ${describe(draft.optJSONObject("manifest"))}\n" +
            "Your edits: $ops"
    }

    private fun showConflict(conflict: SyncResult.Conflict, draft: JSONObject) {
        val editList = DraftEditor.editsOf(draft)
        val edits = editList.size
        val manifestPush = editList.any { it.isLocalOnly }
        AlertDialog.Builder(this)
            .setTitle("Sync conflict")
            .setMessage("${conflict.message}\n\nWorkstation is at revision " +
                "${conflict.serverRevision}. Your phone draft has $edits edit(s) " +
                "based on revision ${draft.optLong("baseRevision")}.\n\n" +
                conflictSummary(conflict.serverManifest, draft) + "\n\n" +
                "Nothing has been overwritten. " +
                if (manifestPush)
                    "This draft adds/removes shots, so Keep mine " +
                        "pushes your whole phone manifest over the " +
                        "workstation copy — workstation changes since " +
                        "your base would be replaced. Choose:"
                else
                    "Keep mine replays your edits on top of the " +
                        "workstation copy. Choose:")
            .setPositiveButton("Keep mine (push over)") { _, _ ->
                syncNow(forceBaseRevision = conflict.serverRevision)
            }
            .setNegativeButton("Take workstation") { _, _ ->
                app.cache.clearDraft(projectId)
                toast("Draft discarded, workstation copy kept")
                load()
            }
            .setNeutralButton("Decide later") { _, _ -> updateSyncLine() }
            .setCancelable(false).show()
    }

    private fun importUris(uris: List<Uri>) {
        val api = app.api() ?: run {
            syncStatus.text = "Not connected — importing needs " +
                "the workstation. Drafts still work offline."
            return
        }
        syncStatus.text = "Importing ${uris.size} file(s)…"
        io({
            val done = mutableListOf<String>()
            for (uri in uris) {
                val name = queryName(uri) ?: "import-${System.currentTimeMillis()}"
                val mime = contentResolver.getType(uri) ?: ""
                val kind = when {
                    mime.startsWith("image/") -> "image"
                    mime.startsWith("audio/") -> "audio"
                    mime.startsWith("video/") -> "video"
                    else -> "other"
                }
                // Stream SAF -> temp file while hashing, then stream
                // the upload: a large video is never held in memory.
                // PUT /v1/projects/{id}/assets/{path}?asset_id=&kind=
                // with X-Sha256; sha prefix avoids name collisions,
                // asset_id registers it in the manifest.
                val tmp = File.createTempFile("xsx-import-", ".tmp", cacheDir)
                try {
                    val digest = java.security.MessageDigest
                        .getInstance("SHA-256")
                    val input = contentResolver.openInputStream(uri)
                        ?: throw IllegalStateException("Could not read $name")
                    input.use { stream ->
                        tmp.outputStream().use { out ->
                            val buffer = ByteArray(64 * 1024)
                            while (true) {
                                val read = stream.read(buffer)
                                if (read < 0) break
                                digest.update(buffer, 0, read)
                                out.write(buffer, 0, read)
                            }
                        }
                    }
                    val sha = digest.digest()
                        .joinToString("") { "%02x".format(it) }
                    val safeName = name.replace(Regex("[^A-Za-z0-9._-]"), "_")
                    val assetId = safeName.substringBeforeLast('.')
                        .take(48).ifBlank { "asset-${sha.take(8)}" }
                    api.uploadAssetFile(projectId,
                        "assets/${sha.take(8)}-$safeName",
                        assetId, kind, tmp, sha)
                    done.add("$name (${humanBytes(tmp.length())}, " +
                        "sha256 ${sha.take(8)}…)")
                } finally {
                    tmp.delete()
                }
            }
            done
        }, onOk = { done ->
            syncStatus.text = "Imported: ${done.joinToString(", ")}"
            load()
        }, onErr = { syncStatus.text = "Import failed: ${it.message}" })
    }

    private fun queryName(uri: Uri): String? {
        contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (idx >= 0 && cursor.moveToFirst()) return cursor.getString(idx)
        }
        return uri.lastPathSegment?.let { File(it).name }
    }

    companion object {
        const val EXTRA_ID = "project_id"
        const val EXTRA_NAME = "project_name"
        const val EXTRA_REVISION = "project_revision"
    }
}
