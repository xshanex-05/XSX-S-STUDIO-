package com.xshanex.xsxstudio.ui

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.data.DraftEditor
import com.xshanex.xsxstudio.net.ApiException
import com.xshanex.xsxstudio.net.ExportItem
import com.xshanex.xsxstudio.net.ProjectSummary
import com.xshanex.xsxstudio.net.RenderJob
import com.xshanex.xsxstudio.net.ServerUrl
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class MainActivity : AppCompatActivity() {
    private lateinit var title: TextView
    private lateinit var status: TextView
    private lateinit var adapter: RowAdapter
    private var tab = "projects"
    private var projects: List<ProjectSummary> = emptyList()
    private var renders: List<RenderJob> = emptyList()
    private var exports: List<ExportItem> = emptyList()
    private val poller = Handler(Looper.getMainLooper())
    private var pendingDownload: ExportItem? = null

    private val saveExport = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")) { uri: Uri? ->
        val item = pendingDownload ?: return@registerForActivityResult
        if (uri == null) return@registerForActivityResult
        val api = app.api() ?: return@registerForActivityResult
        status.text = "Downloading ${item.name}…"
        io({
            val tmp = File(cacheDir, "export-download")
            // sha256 verified inside download(); mismatch discards.
            api.download(item.downloadPath, tmp, item.sha256)
            contentResolver.openOutputStream(uri)?.use { out ->
                tmp.inputStream().use { it.copyTo(out) }
            } ?: throw IllegalStateException("Could not open destination")
            tmp.delete()
        }, onOk = { status.text = "Saved ${item.name}" })
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!app.secure.isPaired()) {
            startActivity(Intent(this, ConnectActivity::class.java)); finish(); return
        }
        setContentView(R.layout.activity_main)
        title = findViewById(R.id.titleText)
        status = findViewById(R.id.statusText)
        val list = findViewById<RecyclerView>(R.id.list)
        list.layoutManager = LinearLayoutManager(this)
        adapter = RowAdapter(emptyList()) { row -> onRow(row) }
        list.adapter = adapter
        findViewById<BottomNavigationView>(R.id.bottomNav)
            .setOnItemSelectedListener { item ->
                tab = when (item.itemId) {
                    R.id.nav_renders -> "renders"
                    R.id.nav_exports -> "exports"
                    R.id.nav_more -> "more"
                    else -> "projects"
                }
                refresh(); true
            }
        refresh()
    }

    override fun onResume() { super.onResume(); schedulePoll() }
    override fun onPause() { super.onPause(); poller.removeCallbacksAndMessages(null) }

    private fun schedulePoll() {
        poller.removeCallbacksAndMessages(null)
        if (tab == "renders" && renders.any { it.isActive }) {
            poller.postDelayed({ refresh(silent = true); schedulePoll() }, 4000)
        }
    }

    private fun refresh(silent: Boolean = false) {
        title.text = when (tab) {
            "renders" -> "Renders"; "exports" -> "Exports"
            "more" -> "More"; else -> "Projects"
        }
        if (tab == "more") { showMore(); return }
        if (!silent) status.text = "Loading…"
        val api = app.api() ?: run {
            // Expired/revoked pairing: cache + drafts stay readable.
            if (loadCache()) status.text =
                "Pairing expired or revoked — showing cached data. " +
                    "Disconnect in More, then pair again."
            else showOfflineEmpty()
            return
        }
        io({
            when (tab) {
                "renders" -> { val r = api.renders()
                    app.cache.putCache("renders", JSONObject().put("renders",
                        JSONArray(r.map { JSONObject(it.raw.toString())
                            .put("project_name", it.projectName) })).toString()); r }
                "exports" -> { val e = api.exports()
                    app.cache.putCache("exports", JSONObject().put("exports",
                        JSONArray(e.map { JSONObject(it.raw.toString())
                            .put("project_id", it.projectId)
                            .put("project_name", it.projectName)
                            .put("download_path", it.downloadPath) })).toString()); e }
                else -> { val p = api.projects()
                    app.cache.putCache("projects", JSONObject().put("projects",
                        JSONArray(p.map { it.raw })).toString()); p }
            }
        }, onOk = { result ->
            @Suppress("UNCHECKED_CAST")
            when (tab) {
                "renders" -> { renders = result as List<RenderJob>; showRenders() }
                "exports" -> { exports = result as List<ExportItem>; showExports() }
                else -> { projects = result as List<ProjectSummary>; showProjects() }
            }
            status.text = workstationLine()
            schedulePoll()
        }, onErr = { err ->
            when {
                err is ApiException && err.status == 401 -> {
                    // Token expired/revoked server-side.
                    if (loadCache()) status.text =
                        "Pairing expired or revoked on the workstation " +
                            "— showing cached data. Pair again from More."
                    else showOfflineEmpty(
                        "Pairing expired or revoked. Pair again from More.")
                }
                // Offline: fall back to cache, say so plainly.
                loadCache() -> status.text = getString(R.string.offline)
                else -> {
                    showOfflineEmpty()
                    status.text =
                        "Could not reach workstation: ${err.message}"
                }
            }
        })
    }

    private fun workstationLine(): String {
        val ws = app.secure.workstationName() ?: app.secure.serverUrl() ?: ""
        val drafts = app.cache.draftProjectIds().size
        val transport = when {
            app.secure.serverUrl()?.let { ServerUrl.isCleartext(it) } == true ->
                " · cleartext LAN (opted in)"
            ws.isNotBlank() -> " · https"
            else -> ""
        }
        return ws + transport +
            if (drafts > 0) " · $drafts unsynced draft(s)" else ""
    }

    /** Offline with nothing cached: still show the workflow and
     *  its limits instead of a blank screen. */
    private fun showOfflineEmpty(note: String =
            "No cached data yet. Connect to the workstation once; " +
                "projects, previews and drafts then work offline.") {
        status.text = note
        adapter.submit(when (tab) {
            "renders" -> listOf(Row("No cached renders",
                "Render jobs need the workstation; finished previews " +
                    "cache for offline replay.", ""))
            "exports" -> listOf(Row("No cached exports",
                "Downloads need the workstation unless already saved " +
                    "to this phone.", ""))
            else -> listOf(
                Row("＋ New Project",
                    "Needs the workstation connection (2D / 3D / Hybrid)",
                    "CREATE", "__new__"),
                Row("No cached projects", note, ""))
        })
    }

    private fun loadCache(): Boolean {
        val text = app.cache.getCache(tab) ?: return false
        val o = runCatching { JSONObject(text) }.getOrNull() ?: return false
        fun objs(key: String): List<JSONObject> {
            val a = o.optJSONArray(key) ?: return emptyList()
            return (0 until a.length()).mapNotNull { a.optJSONObject(it) }
        }
        when (tab) {
            "renders" -> { renders = objs("renders").map {
                RenderJob.from(it, it.optString("project_name")) }; showRenders() }
            "exports" -> { exports = objs("exports")
                .filter { it.optString("path").isNotBlank() }.map {
                    ExportItem.from(it, it.optString("project_id"),
                        it.optString("project_name"),
                        it.optString("download_path")) }; showExports() }
            else -> { projects = objs("projects").map { ProjectSummary.from(it) }; showProjects() }
        }
        return true
    }

    private fun showProjects() = adapter.submit(listOf(Row("＋ New Project", "Create on workstation via XSX API", "CREATE", "__new__")) + projects.map { p ->
        Row(p.name,
            "${p.dimension.uppercase()} · ${p.status} · rev ${p.revision}" +
                if (p.updatedAt.isNotBlank()) " · ${p.updatedAt}" else "",
            if (app.cache.hasDraft(p.id)) "UNSYNED DRAFT" else "OPEN",
            p.id)
    }.ifEmpty { listOf(Row("No projects yet", "Create one on the workstation, then pull to refresh here.", "")) })

    /** New 2D / 3D / Hybrid project on the workstation (the server
     *  creates the manifest; creation needs the connection — there
     *  is no offline create, see Limits). */
    private fun newProjectDialog() {
        val pad = (20 * resources.displayMetrics.density).toInt()
        val nameInput = EditText(this).apply { hint = "Project name" }
        val dims = RadioGroup(this).apply {
            orientation = RadioGroup.VERTICAL
            listOf("2D / Motion Graphics" to "2d",
                "3D Animation" to "3d",
                "Hybrid (2D + 3D)" to "hybrid").forEach { (label, value) ->
                addView(RadioButton(this@MainActivity).apply {
                    id = android.view.View.generateViewId()
                    text = label; tag = value
                    minHeight = (48 * resources.displayMetrics.density).toInt()
                })
            }
            check(getChildAt(1).id)
        }
        val fpsInput = EditText(this).apply {
            hint = "FPS (e.g. 24)"; setText("24")
            inputType = InputType.TYPE_CLASS_NUMBER or
                InputType.TYPE_NUMBER_FLAG_DECIMAL
        }
        val durationInput = EditText(this).apply {
            hint = "Duration seconds (e.g. 4)"; setText("4")
            inputType = fpsInput.inputType
        }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad / 2, pad, 0)
            addView(nameInput); addView(dims)
            addView(fpsInput); addView(durationInput)
        }
        AlertDialog.Builder(this).setTitle("New Project").setView(box)
            .setPositiveButton("Create") { _, _ ->
                val name = nameInput.text.toString().trim()
                    .ifBlank { "Untitled Animation" }
                val dim = (dims.findViewById<RadioButton>(
                    dims.checkedRadioButtonId)?.tag as? String) ?: "3d"
                val fps = fpsInput.text.toString().toDoubleOrNull()
                val duration = durationInput.text.toString().toDoubleOrNull()
                if (fps == null || fps <= 0 || fps > 240 ||
                    duration == null || duration <= 0 || duration > 3600) {
                    toast("Enter fps (0–240) and duration (0–3600s).")
                    return@setPositiveButton
                }
                val api = app.api() ?: run {
                    toast("Not connected — creating a project needs " +
                        "the workstation. Drafts still work offline.")
                    return@setPositiveButton
                }
                status.text = "Creating $name…"
                io({ api.createProject(name, dim, fps, duration) },
                    onOk = { detail ->
                        status.text = "Created $name"
                        tab = "projects"
                        startActivity(Intent(this, ProjectActivity::class.java)
                            .putExtra(ProjectActivity.EXTRA_ID,
                                detail.summary.id)
                            .putExtra(ProjectActivity.EXTRA_NAME, name)
                            .putExtra(ProjectActivity.EXTRA_REVISION,
                                detail.summary.revision))
                    },
                    onErr = { status.text =
                        "Create failed (offline?): ${it.message}" })
            }.setNegativeButton("Cancel", null).show()
    }
    private fun showRenders() = adapter.submit(renders.map { j ->
        // Server reports status + frame range, no progress percentage.
        Row("${j.projectName} · ${j.kind}",
            listOf(j.status, "frames ${j.frameStart}–${j.frameEnd}",
                j.queuedAt, j.message)
                .filter { it.isNotBlank() }.joinToString(" · "),
            if (j.isActive) "TAP TO CANCEL" else j.status.uppercase(), j.id)
    }.ifEmpty { listOf(Row("No render jobs", "Start one from a project.", "")) })

    private fun showExports() = adapter.submit(exports.map { e ->
        Row(e.name, listOf(e.projectName, e.path, humanBytes(e.sizeBytes))
            .filter { it.isNotBlank() }.joinToString(" · "),
            if (e.isPng) "PREVIEW · DOWNLOAD" else "DOWNLOAD", e.id)
    }.ifEmpty { listOf(Row("No exports yet", "Finished renders appear here.", "")) })

    private fun showMore() {
        status.text = workstationLine()
        val url = app.secure.serverUrl() ?: "not paired"
        val transport = when {
            ServerUrl.isCleartext(url) ->
                "cleartext http on your LAN (explicitly opted in)"
            url.startsWith("https://") -> "https"
            else -> url
        }
        val expiry = app.secure.expiresAt().let { exp ->
            if (exp <= 0) "expiry unknown on this phone (pasted token); " +
                "the workstation still enforces it"
            else "token expires " + SimpleDateFormat(
                "yyyy-MM-dd HH:mm", Locale.US).format(Date(exp * 1000))
        }
        adapter.submit(listOf(
            Row("Connection", "$url · $transport\n$expiry\n" +
                "Token encrypted in Android Keystore, never backed up.",
                "", "connection"),
            Row("Connection diagnostics",
                "Network, transport, token expiry, workstation health",
                "", "diagnostics"),
            Row("Offline drafts",
                "${app.cache.draftProjectIds().size} unsynced draft(s) " +
                    "on this phone — tap to review and open",
                "", "drafts"),
            Row("What this phone can and cannot do", "Heavy-work limits, honestly", "", "limits"),
            Row("Refresh", "Reload the current tab from the workstation", "", "refresh"),
            Row("Disconnect this phone",
                "Revoke the token on the workstation, then delete it " +
                    "and its Keystore key from this phone", "", "disconnect"),
        ))
    }

    private fun onRow(row: Row) {
        when (tab) {
            "projects" -> if (row.key == "__new__") newProjectDialog() else projects.firstOrNull { it.id == row.key }?.let { p ->
                startActivity(Intent(this, ProjectActivity::class.java)
                    .putExtra(ProjectActivity.EXTRA_ID, p.id)
                    .putExtra(ProjectActivity.EXTRA_NAME, p.name)
                    .putExtra(ProjectActivity.EXTRA_REVISION, p.revision))
            }
            "renders" -> renders.firstOrNull { it.id == row.key }?.let { job ->
                showRenderDetail(job)
            }
            "exports" -> exports.firstOrNull { it.id == row.key }?.let { item ->
                val options = if (item.isPng)
                    arrayOf("Play preview frames", "Download to phone")
                else arrayOf("Download to phone")
                AlertDialog.Builder(this).setTitle(item.name)
                    .setItems(options) { _, which ->
                        if (options[which].startsWith("Play")) {
                            startActivity(Intent(this, PreviewActivity::class.java)
                                .putExtra(PreviewActivity.EXTRA_EXPORT_PROJECT_ID,
                                    item.projectId)
                                .putExtra(PreviewActivity.EXTRA_TITLE,
                                    "${item.projectName} exports"))
                        } else {
                            pendingDownload = item
                            saveExport.launch(item.name)
                        }
                    }.show()
            }
            "more" -> when (row.key) {
                "connection" -> startActivity(
                    Intent(this, DiagnosticsActivity::class.java))
                "diagnostics" -> startActivity(
                    Intent(this, DiagnosticsActivity::class.java))
                "drafts" -> showDrafts()
                "limits" -> startActivity(Intent(this, LimitsActivity::class.java))
                "refresh" -> { tab = "projects"; refresh() }
                "disconnect" -> AlertDialog.Builder(this)
                    .setTitle("Disconnect this phone?")
                    .setMessage("The pairing token is revoked on the " +
                        "workstation, then deleted from this phone " +
                        "together with its Keystore key and any " +
                        "cleartext opt-in. Drafts stay until you sync " +
                        "or discard them in each project.")
                    .setPositiveButton("Revoke and disconnect") { _, _ ->
                        val api = app.api()
                        io({
                            // Revoke server-side first, while the
                            // token still exists; report honestly
                            // if that could not be confirmed.
                            if (api == null) false
                            else runCatching { api.revoke(); true }
                                .getOrDefault(false)
                        }, onOk = { revoked ->
                            app.secure.clear()
                            if (!revoked) toast(
                                "Removed from this phone, but revocation " +
                                    "on the workstation was not confirmed " +
                                    "(offline?). The token stays valid " +
                                    "there until it expires or is revoked " +
                                    "on the workstation.")
                            startActivity(Intent(this, ConnectActivity::class.java))
                            finish()
                        })
                    }.setNegativeButton("Keep", null).show()
            }
        }
    }

    /** Offline drafts browser: every unsynced draft on this phone,
     *  with edit count and base revision; tap opens the project
     *  (cached copy + draft work fully offline, Sync when back). */
    private fun showDrafts() {
        val drafts = app.cache.draftProjectIds().mapNotNull { key ->
            // File name is the sanitized id; the draft body carries
            // the real projectId, prefer it.
            val draft = app.cache.draft(key) ?: return@mapNotNull null
            draft.optString("projectId", key) to draft
        }
        if (drafts.isEmpty()) {
            AlertDialog.Builder(this).setTitle("Offline drafts")
                .setMessage("No unsynced drafts. Edits you make " +
                    "offline are kept here until Sync succeeds.")
                .setPositiveButton("Close", null).show()
            return
        }
        val labels = drafts.map { (id, draft) ->
            val name = draft.optJSONObject("manifest")
                ?.optJSONObject("project")?.optString("name", id) ?: id
            "$name — ${DraftEditor.editsOf(draft).size} edit(s), " +
                "base rev ${draft.optLong("baseRevision")}"
        }.toTypedArray()
        AlertDialog.Builder(this).setTitle("Offline drafts")
            .setItems(labels) { _, which ->
                val (id, draft) = drafts[which]
                val name = draft.optJSONObject("manifest")
                    ?.optJSONObject("project")?.optString("name", id) ?: id
                startActivity(Intent(this, ProjectActivity::class.java)
                    .putExtra(ProjectActivity.EXTRA_ID, id)
                    .putExtra(ProjectActivity.EXTRA_NAME, name)
                    .putExtra(ProjectActivity.EXTRA_REVISION,
                        draft.optLong("baseRevision")))
            }.setNegativeButton("Close", null).show()
    }

    /** Render queue detail: fresh status from the workstation when
     *  reachable (GET renders/{job}), cancel for active jobs. The
     *  server reports status only — no invented progress. */
    private fun showRenderDetail(job: RenderJob) {
        fun dialog(j: RenderJob, note: String) {
            val builder = AlertDialog.Builder(this)
                .setTitle("${j.projectName} · ${j.kind} render")
                .setMessage("Status: ${j.status}\n" +
                    "Frames: ${j.frameStart}–${j.frameEnd}\n" +
                    (if (j.queuedAt.isNotBlank())
                        "Queued: ${j.queuedAt}\n" else "") +
                    (if (j.message.isNotBlank())
                        "Detail: ${j.message}\n" else "") +
                    "Job: ${j.id}" + note)
                .setNegativeButton("Close", null)
            if (j.isActive) builder.setPositiveButton("Cancel render") { _, _ ->
                confirmCancel(j)
            }
            builder.show()
        }
        val api = app.api() ?: run {
            dialog(job, "\n\nOffline: showing last known status.")
            return
        }
        io({ api.render(job.projectId, job.id) },
            onOk = { fresh ->
                dialog(fresh.copy(projectName = job.projectName), "") },
            onErr = { dialog(job,
                "\n\nCould not refresh (${it.message}); " +
                    "showing last known status.") })
    }

    private fun confirmCancel(job: RenderJob) {
        AlertDialog.Builder(this)
            .setTitle("Cancel render?")
            .setMessage("${job.projectName} (${job.kind}) is ${job.status}.")
            .setPositiveButton("Cancel render") { _, _ ->
                val api = app.api() ?: return@setPositiveButton
                io({ api.cancelRender(job.projectId, job.id) },
                    onOk = { toast("Cancel requested"); refresh(silent = true) })
            }.setNegativeButton("Keep rendering", null).show()
    }
}
