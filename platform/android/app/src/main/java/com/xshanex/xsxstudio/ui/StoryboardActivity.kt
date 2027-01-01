package com.xshanex.xsxstudio.ui

import android.os.Bundle
import android.text.InputType
import android.widget.EditText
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

/**
 * Storyboard / shots: add, edit, delete and set status by touch.
 * Every change is written to the on-phone draft immediately
 * (offline-safe), then pushed with Sync from the project screen.
 * Field/status edits are server patch ops (shot.update /
 * status.set, fields exactly the server's patchable set); add and
 * delete are phone-local draft ops that sync by manifest PUT
 * under the same conflict rule.
 */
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
            shots.firstOrNull { it.optString("id") == row.key }
                ?.let { shotMenu(it) }
        }
        list.adapter = adapter
        val actions = findViewById<LinearLayout>(R.id.actionRow)
        chipButton(actions, "＋ Add shot", filled = true) { addShot() }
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
                "Unsaved draft (${DraftEditor.editsOf(draft).size} " +
                    "edit(s)) — sync from the project screen."
            else "Tap a shot to edit it. Works offline as a draft.")
            return
        }
        val api = app.api() ?: run {
            sub.text = "Not connected and no cached copy yet. " +
                "Open the project while connected first."
            return
        }
        sub.text = "Loading…"
        io({ api.project(projectId) }, onOk = { d ->
            app.cache.putCache("project-$projectId",
                JSONObject().put("revision", d.summary.revision)
                    .put("manifest", d.manifest).toString())
            show(d.manifest, "Tap a shot to edit it.")
        }, onErr = { sub.text = "Could not load: ${it.message}" })
    }

    private fun show(manifest: JSONObject, note: String) {
        sub.text = note
        val project = manifest.optJSONObject("project") ?: manifest
        shots = DraftEditor.shots(project)
        adapter.submit(shots.mapIndexed { i, s ->
            Row("${i + 1}. ${s.optString("id", "shot")}",
                listOf(
                    "scene ${s.optString("scene_id", s.optString("sceneId"))}",
                    "camera ${s.optString("camera_id", s.optString("cameraId"))}",
                    "${s.optDouble("start", s.optDouble("start_time", 0.0))}s–" +
                        "${s.optDouble("end", s.optDouble("end_time", 0.0))}s",
                    s.optString("subject"),
                    s.optString("purpose"),
                ).filter { it.isNotBlank() && !it.endsWith(" ") }
                    .joinToString(" · "),
                (project.optJSONObject("metadata")
                    ?.optJSONObject("shot_status")
                    ?.optString(s.optString("id"), "")
                    ?.takeIf { it.isNotBlank() }
                    ?: project.optJSONObject("metadata")
                        ?.optString("status", "draft") ?: "draft")
                    .uppercase(),
                s.optString("id"))
        }.ifEmpty {
            listOf(Row("No shots yet",
                "Tap Add shot, or plan shots on the workstation.", ""))
        })
    }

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

    private fun applyEdit(edit: Edit, message: String) {
        val draft = ensureDraft() ?: return
        DraftEditor.apply(draft, edit)
        app.cache.saveDraft(projectId, draft)
        toast(message)
        load()
    }

    private fun shotMenu(shot: JSONObject) {
        val options = arrayOf("Edit shot", "Set status", "Delete shot")
        AlertDialog.Builder(this)
            .setTitle("Shot ${shot.optString("id")}")
            .setItems(options) { _, which ->
                when (which) {
                    0 -> editShot(shot)
                    1 -> editStatus(shot)
                    else -> AlertDialog.Builder(this)
                        .setTitle("Delete shot ${shot.optString("id")}?")
                        .setMessage("Saved to the draft now; the " +
                            "workstation copy changes only on Sync. " +
                            "Discard the draft to undo before syncing.")
                        .setPositiveButton("Delete") { _, _ ->
                            applyEdit(Edit.shotDelete(
                                shot.optString("id")),
                                "Shot deleted in draft")
                        }.setNegativeButton("Keep", null).show()
                }
            }.show()
    }

    private fun numberInput(hint: String, value: String) =
        EditText(this).apply {
            this.hint = hint; setText(value)
            inputType = InputType.TYPE_CLASS_NUMBER or
                InputType.TYPE_NUMBER_FLAG_DECIMAL or
                InputType.TYPE_NUMBER_FLAG_SIGNED
        }

    private fun textInput(hint: String, value: String) =
        EditText(this).apply { this.hint = hint; setText(value) }

    private fun formBox(vararg inputs: EditText) =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 24, 48, 0)
            inputs.forEach { addView(it) }
        }

    /** shot.update with exactly the server's patchable fields. */
    private fun editShot(shot: JSONObject) {
        val start = numberInput("Start (seconds)",
            shot.optDouble("start", 0.0).toString())
        val end = numberInput("End (seconds)",
            shot.optDouble("end", 0.0).toString())
        val subject = textInput("Subject", shot.optString("subject"))
        val purpose = textInput("Purpose", shot.optString("purpose"))
        val scale = textInput("Scale (e.g. wide, close)",
            shot.optString("scale"))
        val scene = textInput("Scene id", shot.optString("scene_id"))
        val camera = textInput("Camera id", shot.optString("camera_id"))
        AlertDialog.Builder(this)
            .setTitle("Edit shot ${shot.optString("id")}")
            .setView(formBox(start, end, subject, purpose, scale,
                scene, camera))
            .setPositiveButton("Save draft") { _, _ ->
                val s = start.text.toString().toDoubleOrNull()
                val e = end.text.toString().toDoubleOrNull()
                if (s == null || e == null || s < 0 || e <= s) {
                    toast("Shot end must be after start (≥ 0).")
                    return@setPositiveButton
                }
                val fields = JSONObject()
                    .put("start", s).put("end", e)
                    .put("subject", subject.text.toString().trim())
                    .put("purpose", purpose.text.toString().trim())
                    .put("scale", scale.text.toString().trim())
                    .put("scene_id", scene.text.toString().trim())
                    .put("camera_id", camera.text.toString().trim())
                applyEdit(Edit.shotUpdate(shot.optString("id"), fields),
                    "Shot saved to draft")
            }.setNegativeButton("Cancel", null).show()
    }

    private fun addShot() {
        val nextStart = shots.maxOfOrNull { it.optDouble("end", 0.0) } ?: 0.0
        val id = textInput("Shot id (e.g. shot_03)",
            "shot_%02d".format(shots.size + 1))
        val start = numberInput("Start (seconds)", nextStart.toString())
        val end = numberInput("End (seconds)",
            (nextStart + 2.0).toString())
        val subject = textInput("Subject", "")
        val purpose = textInput("Purpose", "")
        val scene = textInput("Scene id", "")
        val camera = textInput("Camera id", "")
        AlertDialog.Builder(this).setTitle("Add shot")
            .setView(formBox(id, start, end, subject, purpose,
                scene, camera))
            .setPositiveButton("Add to draft") { _, _ ->
                val shotId = id.text.toString().trim()
                val s = start.text.toString().toDoubleOrNull()
                val e = end.text.toString().toDoubleOrNull()
                when {
                    shotId.isBlank() ->
                        toast("Shot id cannot be empty.")
                    shots.any { it.optString("id") == shotId } ->
                        toast("A shot with id $shotId already exists.")
                    s == null || e == null || s < 0 || e <= s ->
                        toast("Shot end must be after start (≥ 0).")
                    else -> applyEdit(Edit.shotAdd(JSONObject()
                        .put("id", shotId).put("start", s).put("end", e)
                        .put("subject", subject.text.toString().trim())
                        .put("purpose", purpose.text.toString().trim())
                        .put("scene_id", scene.text.toString().trim())
                        .put("camera_id", camera.text.toString().trim())),
                        "Shot added to draft")
                }
            }.setNegativeButton("Cancel", null).show()
    }

    private fun editStatus(shot: JSONObject) {
        // Exactly the server's status.set values.
        val statuses = Edit.STATUSES.toTypedArray()
        AlertDialog.Builder(this)
            .setTitle("Shot ${shot.optString("id")} status")
            .setItems(statuses) { _, which ->
                applyEdit(Edit.statusSet(statuses[which],
                    shot.optString("id")), "Status saved to draft")
            }.show()
    }
}
