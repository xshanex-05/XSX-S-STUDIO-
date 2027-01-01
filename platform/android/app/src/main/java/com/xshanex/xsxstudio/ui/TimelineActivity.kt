package com.xshanex.xsxstudio.ui

import android.os.Bundle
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
 * Lightweight timeline: add, edit and delete keyframes by touch.
 * Every edit is written to the on-phone draft immediately
 * (offline-safe), then pushed with Sync from the project screen.
 * Keys can be added to an existing motion (a new channel name
 * creates its track); creating a motion is workstation authoring.
 * The last key of a track cannot be deleted (server rule).
 */
class TimelineActivity : AppCompatActivity() {
    private lateinit var projectId: String
    private lateinit var adapter: RowAdapter
    private lateinit var sub: TextView
    private var keys: List<DraftEditor.KeyRow> = emptyList()
    private var project: JSONObject = JSONObject()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_list)
        projectId = intent.getStringExtra(ProjectActivity.EXTRA_ID)
            ?: run { finish(); return }
        findViewById<TextView>(R.id.screenTitle).text = "Timeline"
        sub = findViewById(R.id.screenSub)
        val list = findViewById<RecyclerView>(R.id.list)
        list.layoutManager = LinearLayoutManager(this)
        adapter = RowAdapter(emptyList()) { row ->
            keys.getOrNull(row.key.toIntOrNull() ?: -1)?.let { keyMenu(it) }
        }
        list.adapter = adapter
        val actions = findViewById<LinearLayout>(R.id.actionRow)
        chipButton(actions, "＋ Add keyframe", filled = true) { addKey() }
        chipButton(actions, "Reload") { load() }
        load()
    }

    private fun load() {
        // Prefer the local draft (unsaved edits), else cached manifest,
        // else fetch. Draft preservation beats freshness here.
        val draft = app.cache.draft(projectId)
        val cached = app.cache.getCache("project-$projectId")
        when {
            draft != null -> show(draft.optJSONObject("manifest"),
                "Showing unsaved draft (${DraftEditor.editsOf(draft).size} edit(s)). Sync from the project screen.")
            cached != null -> show(JSONObject(cached).optJSONObject("manifest"),
                "Tap a keyframe to edit or delete it. Edits save offline as a draft.")
            else -> {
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
                    show(d.manifest, "Tap a keyframe to edit or delete it.")
                }, onErr = { sub.text = "Could not load: ${it.message}" })
            }
        }
    }

    private fun show(manifest: JSONObject?, note: String) {
        sub.text = note
        project = manifest?.optJSONObject("project") ?: manifest ?: JSONObject()
        keys = DraftEditor.keyframes(project)
        adapter.submit(keys.mapIndexed { i, k ->
            Row("${k.motion} · ${k.channel}",
                "t = %.3fs · value = %.4f".format(k.time, k.value),
                "EDIT", i.toString())
        }.ifEmpty {
            listOf(Row("No keyframes in this project",
                "Author motion on the workstation; timing tweaks appear here.", ""))
        })
    }

    private fun ensureDraft(): JSONObject? {
        app.cache.draft(projectId)?.let { return it }
        val cached = app.cache.getCache("project-$projectId") ?: run {
            toast("Open the project once while connected first."); return null
        }
        val o = JSONObject(cached)
        val draft = DraftEditor.newDraft(projectId, o.optLong("revision", 0),
            o.optJSONObject("manifest") ?: JSONObject())
        app.cache.saveDraft(projectId, draft)
        return draft
    }

    private fun keyMenu(key: DraftEditor.KeyRow) {
        AlertDialog.Builder(this)
            .setTitle("${key.motion} · ${key.channel} @ ${key.time}s")
            .setItems(arrayOf("Edit keyframe", "Delete keyframe")) { _, which ->
                if (which == 0) editKey(key) else deleteKey(key)
            }.show()
    }

    private fun deleteKey(key: DraftEditor.KeyRow) {
        if (DraftEditor.trackKeyCount(project, key.motion,
                key.channel) <= 1) {
            toast("A track needs at least one key — the last key " +
                "cannot be deleted. Edit it instead.")
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Delete keyframe?")
            .setMessage("${key.motion} · ${key.channel} @ ${key.time}s " +
                "(value ${key.value}). Saved to the draft now; the " +
                "workstation copy changes only on Sync.")
            .setPositiveButton("Delete") { _, _ ->
                val draft = ensureDraft() ?: return@setPositiveButton
                DraftEditor.apply(draft, Edit.keyframeDelete(
                    key.motion, key.channel, key.time))
                app.cache.saveDraft(projectId, draft)
                toast("Keyframe deleted in draft")
                load()
            }.setNegativeButton("Keep", null).show()
    }

    private fun addKey() {
        val motions = DraftEditor.motionNames(project)
        if (motions.isEmpty()) {
            toast("No motions in this project yet. Author motion on " +
                "the workstation first; keys can then be added here.")
            return
        }
        AlertDialog.Builder(this).setTitle("Add keyframe to motion")
            .setItems(motions.toTypedArray()) { _, which ->
                val motion = motions[which]
                val channels = DraftEditor.channels(project, motion)
                val channelInput = EditText(this).apply {
                    hint = "Channel" + if (channels.isNotEmpty())
                        " (existing: ${channels.joinToString(", ")})" else ""
                    if (channels.isNotEmpty()) setText(channels.first())
                }
                val timeInput = EditText(this).apply {
                    hint = "Time (seconds)"
                    inputType = android.text.InputType.TYPE_CLASS_NUMBER or
                        android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL
                }
                val valueInput = EditText(this).apply {
                    hint = "Value"
                    inputType = timeInput.inputType or
                        android.text.InputType.TYPE_NUMBER_FLAG_SIGNED
                }
                val box = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(48, 24, 48, 0)
                    addView(channelInput); addView(timeInput)
                    addView(valueInput)
                }
                AlertDialog.Builder(this)
                    .setTitle("New key · $motion")
                    .setView(box)
                    .setPositiveButton("Add to draft") { _, _ ->
                        val channel = channelInput.text.toString().trim()
                        val time = timeInput.text.toString().toDoubleOrNull()
                        val value = valueInput.text.toString().toDoubleOrNull()
                        if (channel.isBlank() || time == null ||
                            value == null || time < 0) {
                            toast("Enter a channel, time (≥ 0) and value.")
                            return@setPositiveButton
                        }
                        val draft = ensureDraft() ?: return@setPositiveButton
                        DraftEditor.apply(draft, Edit.keyframeSet(
                            motion, channel, time, value))
                        app.cache.saveDraft(projectId, draft)
                        toast("Keyframe added to draft")
                        load()
                    }.setNegativeButton("Cancel", null).show()
            }.show()
    }

    private fun editKey(key: DraftEditor.KeyRow) {
        val timeInput = EditText(this).apply {
            setText(key.time.toString()); hint = "Time (seconds)"
            inputType = android.text.InputType.TYPE_CLASS_NUMBER or
                android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL or
                android.text.InputType.TYPE_NUMBER_FLAG_SIGNED
        }
        val valueInput = EditText(this).apply {
            setText(key.value.toString()); hint = "Value"
            inputType = timeInput.inputType
        }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 24, 48, 0)
            addView(timeInput); addView(valueInput)
        }
        AlertDialog.Builder(this)
            .setTitle("${key.motion} · ${key.channel} #${key.index}")
            .setView(box)
            .setPositiveButton("Save draft") { _, _ ->
                val time = timeInput.text.toString().toDoubleOrNull()
                val value = valueInput.text.toString().toDoubleOrNull()
                if (time == null || value == null || time < 0) {
                    toast("Enter a valid time (≥ 0) and value."); return@setPositiveButton
                }
                val draft = ensureDraft() ?: return@setPositiveButton
                // Server keyframe.set replaces the key AT that time;
                // moving a key is set(new) then delete(old), in that
                // order so the track never empties.
                DraftEditor.apply(draft,
                    Edit.keyframeSet(key.motion, key.channel, time, value))
                if (time != key.time) DraftEditor.apply(draft,
                    Edit.keyframeDelete(key.motion, key.channel, key.time))
                app.cache.saveDraft(projectId, draft)
                toast("Saved to draft — sync when ready")
                load()
            }.setNegativeButton("Cancel", null).show()
    }
}
