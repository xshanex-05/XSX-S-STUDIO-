package com.xshanex.xsxstudio.ui

import android.graphics.BitmapFactory
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.ImageView
import android.widget.SeekBar
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.xshanex.xsxstudio.R
import java.io.File

/**
 * Frame-sequence player. Frames come from the workstation
 * (project preview frames or an export's frames), are cached on
 * disk, then played locally — scrubbing works offline afterwards.
 */
class PreviewActivity : AppCompatActivity() {
    private lateinit var image: ImageView
    private lateinit var label: TextView
    private lateinit var scrub: SeekBar
    private lateinit var playButton: MaterialButton
    private var frames: List<File> = emptyList()
    private var fps = 24.0
    private var index = 0
    private var playing = false
    private val handler = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            if (!playing || frames.isEmpty()) return
            show((index + 1) % frames.size)
            handler.postDelayed(this, (1000.0 / fps.coerceIn(1.0, 60.0)).toLong())
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_preview)
        image = findViewById(R.id.frameImage)
        label = findViewById(R.id.frameLabel)
        scrub = findViewById(R.id.scrub)
        playButton = findViewById(R.id.playButton)
        findViewById<TextView>(R.id.previewTitle).text =
            intent.getStringExtra(EXTRA_TITLE) ?: "Preview"
        label.text = "Loading frames from workstation…"

        playButton.setOnClickListener { setPlaying(!playing) }
        findViewById<MaterialButton>(R.id.prevButton).setOnClickListener {
            setPlaying(false); if (frames.isNotEmpty()) show((index - 1 + frames.size) % frames.size)
        }
        findViewById<MaterialButton>(R.id.nextButton).setOnClickListener {
            setPlaying(false); if (frames.isNotEmpty()) show((index + 1) % frames.size)
        }
        scrub.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(sb: SeekBar?, progress: Int, fromUser: Boolean) {
                if (fromUser) { setPlaying(false); show(progress) }
            }
            override fun onStartTrackingTouch(sb: SeekBar?) {}
            override fun onStopTrackingTouch(sb: SeekBar?) {}
        })
        loadFrames()
    }

    override fun onPause() { super.onPause(); setPlaying(false) }

    private fun setPlaying(on: Boolean) {
        playing = on && frames.size > 1
        playButton.text = if (playing) "Pause" else "Play"
        handler.removeCallbacks(tick)
        if (playing) handler.postDelayed(tick, (1000.0 / fps).toLong())
    }

    private fun show(i: Int) {
        if (frames.isEmpty()) return
        index = i.coerceIn(0, frames.size - 1)
        BitmapFactory.decodeFile(frames[index].absolutePath)?.let { image.setImageBitmap(it) }
        scrub.progress = index
        label.text = "Frame ${index + 1} / ${frames.size} · " +
            "%.2fs @ $fps fps".format(index / fps)
    }

    private fun loadFrames() {
        val api = app.api() ?: run { label.text = "Not connected."; return }
        val projectId = intent.getStringExtra(EXTRA_PROJECT_ID)
        val exportProjectId = intent.getStringExtra(EXTRA_EXPORT_PROJECT_ID)
        val cacheKey = ((projectId ?: exportProjectId ?: "preview") +
            if (exportProjectId != null) "-exports" else "-preview")
            .replace(Regex("[^A-Za-z0-9._-]"), "_")
        io({
            val (remoteFps, paths) = when {
                exportProjectId != null -> api.exportFrames(exportProjectId)
                projectId != null -> api.previewFrames(projectId)
                else -> throw IllegalStateException("No project given")
            }
            if (paths.isEmpty()) throw IllegalStateException(
                "No preview frames yet. Start a preview render on the workstation first.")
            val dir = File(app.cache.framesDir, cacheKey).apply { mkdirs() }
            val files = paths.mapIndexed { i, path ->
                val ext = path.substringAfterLast('.', "png").take(5)
                val dest = File(dir, "frame_%05d.%s".format(i, ext))
                if (!dest.exists() || dest.length() == 0L) api.download(path, dest)
                dest
            }
            remoteFps to files
        }, onOk = { (remoteFps, files) ->
            fps = if (remoteFps > 0) remoteFps else 24.0
            frames = files
            scrub.max = (files.size - 1).coerceAtLeast(0)
            show(0)
            setPlaying(true)
        }, onErr = { err ->
            // Offline replay from cache if we have it.
            val dir = File(app.cache.framesDir, cacheKey)
            val cached = dir.listFiles()?.sortedBy { it.name } ?: emptyList()
            if (cached.isNotEmpty()) {
                frames = cached
                scrub.max = (cached.size - 1).coerceAtLeast(0)
                show(0)
                label.text = "Offline — cached frames. " + label.text
            } else label.text = "Could not load preview: ${err.message}"
        })
    }

    companion object {
        const val EXTRA_PROJECT_ID = "preview_project_id"
        /** Project whose export PNGs to play (exports are per-project). */
        const val EXTRA_EXPORT_PROJECT_ID = "preview_export_project_id"
        const val EXTRA_TITLE = "preview_title"
    }
}
