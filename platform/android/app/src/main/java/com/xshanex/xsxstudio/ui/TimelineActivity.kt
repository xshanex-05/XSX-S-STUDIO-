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
 * Lightweight timeline: edit keyframe time/value by touch.
 * Every edit is written to the on-phone draft immediately
 * (offline-safe), then pushed with Sync from the project screen.
 */
class TimelineActivity : AppCompatActivity() {
    private lateinit var projectId: String
    private lateinit var adapter: RowAdapter
    private lateinit var sub: TextView
    private var keys: List<DraftEditor.KeyRow> = emptyList()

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
            keys.getOrNull(row.key.toIntOrNull() ?: -1)?.let { editKey(it) }
        }
        list.adapter = adapter
        val actions = findViewById<LinearLayout>(R.id.actionRow)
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
                "Tap a keyframe to edit its time and value. Edits save offline as a draft.")
            else -> {
                val api = app.api() ?: return
                sub.text = "Loading…"
                io({ api.project(projectId) }, onOk = { d ->
                    app.cache.putCache("project-$projectId",
                        JSONObject().put("revision", d.summary.revision)
                            .put("manifest", d.manifest).toString())
                    show(d.manifest, "Tap a keyframe to edit its time and value.")
                })
            }
        }
    }

    private fun show(manifest: JSONObject?, note: String) {
        sub.text = note
        val project = manifest?.optJSONObject("project") ?: manifest ?: JSONObject()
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
