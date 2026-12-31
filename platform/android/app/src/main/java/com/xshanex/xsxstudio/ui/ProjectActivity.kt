package com.xshanex.xsxstudio.ui

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.data.DraftEditor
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
            importPicker.launch(arrayOf("image/*", "audio/*"))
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

    private fun load() {
        val api = app.api() ?: return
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
                val cached = app.cache.getCache("project-$projectId")
                if (cached != null) {
                    val o = JSONObject(cached)
                    val manifest = o.optJSONObject("manifest") ?: JSONObject()
                    val proj = manifest.optJSONObject("project") ?: JSONObject()
                    detail = ProjectDetail.from(JSONObject()
                        .put("id", projectId)
                        .put("revision", o.optLong("revision", 0))
                        .put("manifest", manifest))
                    meta.text = getString(R.string.offline)
                    showTab()
                } else meta.text = "Could not load: ${err.message}"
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
                   sub: (JSONObject) -> String, badge: (JSONObject) -> String): List<Row> {
            if (arr == null) return emptyList()
            return (0 until arr.length()).mapNotNull { i ->
                val o = arr.optJSONObject(i) ?: return@mapNotNull null
                val title = titleKeys.firstNotNullOfOrNull {
                    o.optString(it).takeIf { s -> s.isNotBlank() } } ?: "Item ${i + 1}"
                Row(title, sub(o), badge(o), title)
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
                    o.optString("sha256").take(12).let { if (it.isBlank()) "" else "sha256 $it…" })
                    .filter { it.isNotBlank() }.joinToString(" · ") },
                { o -> o.optString("kind", "asset").uppercase() })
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

    private fun onRow(row: Row) {
        when (row.key) {
            "Scenes", "Characters", "Assets", "Shots" -> { tab = row.key; showTab() }
            "Timeline" -> startActivity(Intent(this, TimelineActivity::class.java)
                .putExtra(EXTRA_ID, projectId)
                .putExtra(EXTRA_NAME, intent.getStringExtra(EXTRA_NAME)))
            "Manifest" -> effectiveManifest()?.let { m ->
                AlertDialog.Builder(this).setTitle("Project manifest")
                    .setMessage(m.toString(2).take(6000))
                    .setPositiveButton("Close", null).show()
            }
            else -> toast(row.title)
        }
    }

    private fun chooseRenderPreset() {
        val kinds = arrayOf("preview", "final")
        AlertDialog.Builder(this).setTitle("Start render on workstation")
            .setMessage("Rendering runs on the Windows workstation, not this phone.")
            .setItems(arrayOf("Preview render (fast)", "Final render")) { _, which ->
                val api = app.api() ?: return@setItems
                // Server job: {kind, frame_start, frame_end} for the
                // whole project duration at manifest fps.
                val fps = detail?.fps() ?: 24.0
                val frames = kotlin.math.max(1,
                    kotlin.math.ceil((detail?.duration() ?: 0.0) * fps).toInt())
                syncStatus.text = "Starting ${kinds[which]} render…"
                io({ api.startRender(projectId, kinds[which], 1, frames) },
                    onOk = { job -> toast("Render ${job.status}: ${job.id}")
                        syncStatus.text = "Render ${job.status} · see Renders tab" })
            }.show()
    }

    /** Push draft if present, otherwise pull latest. 409 -> conflict UI. */
    private fun syncNow(forceBaseRevision: Long? = null) {
        val api = app.api() ?: return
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
            onErr = { syncStatus.text = "Push failed, draft kept: ${it.message}" })
    }

    private fun showConflict(conflict: SyncResult.Conflict, draft: JSONObject) {
        val edits = DraftEditor.editsOf(draft).size
        AlertDialog.Builder(this)
            .setTitle("Sync conflict")
            .setMessage("${conflict.message}\n\nWorkstation is at revision " +
                "${conflict.serverRevision}. Your phone draft has $edits edit(s) " +
                "based on revision ${draft.optLong("baseRevision")}.\n\n" +
                "Nothing has been overwritten. Choose:")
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
        val api = app.api() ?: return
        syncStatus.text = "Importing ${uris.size} file(s)…"
        io({
            val done = mutableListOf<String>()
            for (uri in uris) {
                val name = queryName(uri) ?: "import-${System.currentTimeMillis()}"
                val mime = contentResolver.getType(uri) ?: ""
                val kind = when {
                    mime.startsWith("image/") -> "image"
                    mime.startsWith("audio/") -> "audio"
                    else -> "other"
                }
                val bytes = contentResolver.openInputStream(uri)?.use { it.readBytes() }
                    ?: throw IllegalStateException("Could not read $name")
                val sha = HttpXsxApi.sha256Hex(bytes)
                // PUT /v1/projects/{id}/assets/{path}?asset_id=&kind=
                // with X-Sha256; sha prefix avoids name collisions,
                // asset_id registers it in the manifest.
                val safeName = name.replace(Regex("[^A-Za-z0-9._-]"), "_")
                val assetId = safeName.substringBeforeLast('.')
                    .take(48).ifBlank { "asset-${sha.take(8)}" }
                api.uploadAsset(projectId, "assets/${sha.take(8)}-$safeName",
                    assetId, kind, bytes)
                done.add("$name (${humanBytes(bytes.size.toLong())}, sha256 ${sha.take(8)}…)")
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
