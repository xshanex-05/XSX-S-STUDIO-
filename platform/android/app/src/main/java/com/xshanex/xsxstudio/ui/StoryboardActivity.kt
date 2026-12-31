package com.xshanex.xsxstudio.ui

import android.os.Bundle
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.xshanex.xsxstudio.R
import com.xshanex.xsxstudio.data.DraftEditor
import com.xshanex.xsxstudio.net.Edit
import org.json.JSONObject

/** Storyboard / shots / status: review shot order, set status by touch. */
class StoryboardActivity : AppCompatActivity() {
    private lateinit var projectId: String
    private lateinit var adapter: RowAdapter
    private lateinit var sub: TextView
    private var shots: List<JSONObject> = emptyList()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_list)
        projectId = intent.getStringExtra(ProjectActivity.EXTRA_ID)
            ?: run { finish(); return }
        findViewById<TextView>(R.id.screenTitle).text = "Storyboard"
        sub = findViewById(R.id.screenSub)
        val list = findViewById<RecyclerView>(R.id.list)
        list.layoutManager = LinearLayoutManager(this)
        adapter = RowAdapter(emptyList()) { row ->
            shots.firstOrNull { it.optString("id") == row.key }?.let { editStatus(it) }
        }
        list.adapter = adapter
        val actions = findViewById<LinearLayout>(R.id.actionRow)
        chipButton(actions, "Reload") { load() }
        load()
    }

    private fun load() {
        val draft = app.cache.draft(projectId)
        val cached = app.cache.getCache("project-$projectId")
        val manifest = draft?.optJSONObject("manifest")
            ?: cached?.let { JSONObject(it).optJSONObject("manifest") }
        if (manifest != null) {
            show(manifest, if (draft != null)
                "Unsaved draft — statuses sync from the project screen."
            else "Tap a shot to change its status. Works offline as a draft.")
            return
        }
        val api = app.api() ?: return
        sub.text = "Loading…"
        io({ api.project(projectId) }, onOk = { d ->
            app.cache.putCache("project-$projectId",
                JSONObject().put("revision", d.summary.revision)
                    .put("manifest", d.manifest).toString())
            show(d.manifest, "Tap a shot to change its status.")
        })
    }

    private fun show(manifest: JSONObject, note: String) {
        sub.text = note
        val project = manifest.optJSONObject("project") ?: manifest
        val arr = project.optJSONObject("director")?.optJSONArray("shots")
        shots = if (arr == null) emptyList()
            else (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }
        adapter.submit(shots.mapIndexed { i, s ->
            Row("${i + 1}. ${s.optString("id", "shot")}",
                listOf(
                    "scene ${s.optString("scene_id", s.optString("sceneId"))}",
                    "camera ${s.optString("camera_id", s.optString("cameraId"))}",
                    "${s.optDouble("start", s.optDouble("start_time", 0.0))}s–" +
                        "${s.optDouble("end", s.optDouble("end_time", 0.0))}s",
                    s.optString("description"),
                ).filter { it.isNotBlank() && !it.endsWith(" ") }.joinToString(" · "),
                (project.optJSONObject("metadata")
                    ?.optJSONObject("shot_status")
                    ?.optString(s.optString("id"), "")?.takeIf { it.isNotBlank() }
                    ?: project.optJSONObject("metadata")
                        ?.optString("status", "draft") ?: "draft").uppercase(),
                s.optString("id"))
        }.ifEmpty {
            listOf(Row("No shots yet", "Plan shots on the workstation director.", ""))
        })
    }

    private fun editStatus(shot: JSONObject) {
        // Exactly the server's status.set values.
        val statuses = Edit.STATUSES.toTypedArray()
        AlertDialog.Builder(this)
            .setTitle("Shot ${shot.optString("id")} status")
            .setItems(statuses) { _, which ->
                val draft = app.cache.draft(projectId) ?: run {
                    val cached = app.cache.getCache("project-$projectId")
                    if (cached == null) { toast("Open the project while connected first."); return@setItems }
                    val o = JSONObject(cached)
                    DraftEditor.newDraft(projectId, o.optLong("revision", 0),
                        o.optJSONObject("manifest") ?: JSONObject())
                }
                DraftEditor.apply(draft,
                    Edit.statusSet(statuses[which], shot.optString("id")))
                app.cache.saveDraft(projectId, draft)
                toast("Status saved to draft")
                load()
            }.show()
    }
}
